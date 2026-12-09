"""
Decision handling for duplicate transaction detection in the PDF processing pipeline.

Handles user decisions (continue/cancel) when duplicate transactions are detected,
including validation, audit logging, file cleanup, and error management.

Internal helpers (validation, retry logic, enhanced processing) are in pdf_decision_helpers.py.
"""

import logging

from pdf_decision_helpers import (
    create_error_response,
    handle_cancel_decision_enhanced,
    handle_continue_decision_enhanced,
    initialize_duplicate_components,
    log_duplicate_decision_with_retry,
    validate_duplicate_decision_inputs,
)

logger = logging.getLogger(__name__)


def handle_duplicate_decision(
    decision: str,
    duplicate_info: dict,
    transactions: list[dict],
    file_data: dict,
    user_id: str | None = None,
    session_id: str | None = None,
) -> dict:
    """
    Handle user decision regarding duplicate transactions with comprehensive error handling.

    Processes the user's decision to either continue with the duplicate
    import or cancel it, implementing robust error handling and recovery mechanisms.

    Args:
        decision: User decision ('continue' or 'cancel')
        duplicate_info: Information about the duplicate transaction(s)
        transactions: List of formatted transaction dictionaries
        file_data: File data containing URL and metadata
        user_id: Optional user identifier for audit purposes
        session_id: Optional session identifier for tracking

    Returns:
        Dictionary containing the result of the decision processing with error details

    Requirements: 3.1, 3.3, 4.1, 4.5, 6.1, 6.2, 6.3
    """
    # Input validation with detailed error messages
    validation_result = validate_duplicate_decision_inputs(
        decision, duplicate_info, transactions, file_data
    )
    if not validation_result["valid"]:
        return validation_result["error_response"]

    # Initialize error tracking
    errors = []
    warnings = []

    try:
        # Component initialization with error handling
        components = initialize_duplicate_components()
        if not components["success"]:
            return create_error_response(
                "component_initialization_failed",
                components["error"],
                errors=["Failed to initialize required components"],
                user_message="System components unavailable. Please try again later.",
            )

        _db = components["db"]
        duplicate_checker = components["duplicate_checker"]
        file_cleanup_manager = components["file_cleanup_manager"]

        # Audit logging with error handling
        audit_result = log_duplicate_decision_with_retry(
            duplicate_checker, decision, duplicate_info, user_id, session_id
        )
        if not audit_result["success"]:
            # The audit failure text is internals (DB error strings). It goes to the server
            # log; the operator gets a static warning. This was the last flow feeding
            # `result["message"]` in duplicate_detection_routes (py/stack-trace-exposure).
            logger.error(
                "Audit logging failed for decision %s: %s",
                decision,
                audit_result["error"],
            )
            warnings.append("Audit logging failed")

        # Process decision with comprehensive error handling
        if decision == "continue":
            return handle_continue_decision_enhanced(
                duplicate_info,
                transactions,
                file_data,
                audit_result["success"],
                errors,
                warnings,
            )
        elif decision == "cancel":
            return handle_cancel_decision_enhanced(
                duplicate_info,
                transactions,
                file_data,
                file_cleanup_manager,
                audit_result["success"],
                errors,
                warnings,
            )
        else:
            return create_error_response(
                "invalid_decision",
                f"Invalid decision: {decision}",
                errors=[f'Decision must be "continue" or "cancel", got: {decision}'],
                user_message="Invalid action selected. Please choose Continue or Cancel.",
            )

    except ImportError as e:
        error_msg = f"Required modules not available: {e!s}"
        return create_error_response(
            "import_error",
            error_msg,
            errors=[error_msg],
            user_message="System components not available. Please contact support.",
        )
    except Exception as e:
        error_msg = f"Unexpected error in duplicate decision handling: {e!s}"
        print(error_msg)
        return create_error_response(
            "unexpected_error",
            error_msg,
            errors=[error_msg],
            user_message="An unexpected error occurred. Please try again or contact support.",
        )


def handle_continue_decision(
    duplicate_info: dict, transactions: list[dict], file_data: dict, log_success: bool
) -> dict:
    """
    Handle the "Continue" decision for duplicate imports.

    When user chooses to continue, process the transaction normally while
    maintaining all existing transaction formatting and database insertion logic.

    Args:
        duplicate_info: Information about the duplicate transaction(s)
        transactions: List of formatted transaction dictionaries
        file_data: File data containing URL and metadata
        log_success: Whether audit logging was successful

    Returns:
        Dictionary containing the result of continue processing

    Requirements: 3.1, 3.3
    """
    try:
        clean_transactions = []
        for transaction in transactions:
            clean_transaction = {
                k: v for k, v in transaction.items() if k != "duplicate_info"
            }
            clean_transactions.append(clean_transaction)

        message_parts = [
            f"Duplicate import approved. Processing {len(clean_transactions)} transaction(s)."
        ]

        if not log_success:
            message_parts.append("Note: Audit logging may have failed.")

        return {
            "success": True,
            "action_taken": "continue",
            "transactions": clean_transactions,
            "cleanup_performed": False,
            "message": " ".join(message_parts),
        }

    except Exception as e:
        # `print` kept the detail on the server; the returned `message` used to carry
        # `{e!s}` all the way to the HTTP response via the route's `result["message"]`
        # (py/stack-trace-exposure, duplicate_detection_routes:70/280). The caller gets a
        # static, caller-safe message; the traceback stays server-side.
        logger.error("Continue decision handling failed", exc_info=e)
        return {
            "success": False,
            "action_taken": "continue_error",
            "transactions": [],
            "cleanup_performed": False,
            "message": "Error processing continue decision",
        }


def handle_cancel_decision(
    duplicate_info: dict,
    transactions: list[dict],
    file_data: dict,
    file_cleanup_manager,
    log_success: bool,
) -> dict:
    """
    Handle the "Cancel" decision for duplicate imports.

    When user chooses to cancel, perform appropriate file cleanup based on
    URL comparison and return user to pre-import state.

    Args:
        duplicate_info: Information about the duplicate transaction(s)
        transactions: List of formatted transaction dictionaries
        file_data: File data containing URL and metadata
        file_cleanup_manager: FileCleanupManager instance for cleanup operations
        log_success: Whether audit logging was successful

    Returns:
        Dictionary containing the result of cancel processing

    Requirements: 4.1, 4.5
    """
    try:
        cleanup_performed = False
        cleanup_details = []

        new_file_url = file_data.get("url", "")
        new_file_id = file_data.get("name", "")

        existing_transactions = duplicate_info.get("existing_transactions", [])

        if existing_transactions:
            existing_file_url = existing_transactions[0].get("ref3", "")

            should_cleanup = file_cleanup_manager.should_cleanup_file(
                new_file_url, existing_file_url
            )

            if should_cleanup:
                cleanup_success = file_cleanup_manager.cleanup_uploaded_file(
                    new_file_url, new_file_id
                )
                if cleanup_success:
                    cleanup_performed = True
                    cleanup_details.append("New file removed successfully.")
                else:
                    cleanup_details.append(
                        "File cleanup attempted but may have failed."
                    )
            else:
                cleanup_details.append("File URLs match - no cleanup performed.")
        else:
            cleanup_success = file_cleanup_manager.cleanup_uploaded_file(
                new_file_url, new_file_id
            )
            if cleanup_success:
                cleanup_performed = True
                cleanup_details.append("New file removed successfully.")
            else:
                cleanup_details.append("File cleanup attempted but may have failed.")

        message_parts = ["Duplicate import cancelled."]
        message_parts.extend(cleanup_details)

        if not log_success:
            message_parts.append("Note: Audit logging may have failed.")

        return {
            "success": True,
            "action_taken": "cancel",
            "transactions": [],
            "cleanup_performed": cleanup_performed,
            "message": " ".join(message_parts),
        }

    except Exception as e:
        print(f"Error in cancel decision handling: {e}")
        return {
            "success": False,
            "action_taken": "cancel_error",
            "transactions": [],
            "cleanup_performed": False,
            "message": f"Error processing cancel decision: {e!s}",
        }
