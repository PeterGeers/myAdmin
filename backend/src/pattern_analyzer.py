"""
Enhanced Pattern Analysis System for Banking Processor

This module is the orchestrator for pattern analysis. It delegates to:
- pattern_detection.py: Pattern detection logic (verb/company extraction, keyword analysis)
- pattern_scoring.py: Pattern scoring, ranking, and prediction
- pattern_storage.py: Database persistence and cache key management
- pattern_cache.py: Multi-level persistent caching (memory/DB/file)

Requirements addressed:
- REQ-PAT-001: Analyze transactions from the last 2 years for pattern discovery
- REQ-PAT-002: Filter patterns by Administration, ReferenceNumber, Debet/Credit values, and Date
- REQ-PAT-003: Create pattern matching based on known variables
- REQ-PAT-004: Implement bank account lookup logic
"""

from typing import Any

from database import DatabaseManager
from pattern_analysis_ops import PatternAnalysisMixin
from pattern_cache import get_pattern_cache
from pattern_detection import (
    analyze_credit_patterns,
    analyze_debet_patterns,
    analyze_reference_patterns,
    extract_company_name,
    extract_compound_verb_from_description,
    extract_keywords,
    extract_reference_number_from_description,
    extract_verb_from_description,
    is_valid_verb,
)
from pattern_scoring import (
    calculate_statistics_from_db_patterns,
    generate_pattern_statistics,
    resolve_pattern_conflicts,
)
from pattern_storage import (
    build_cache_key,
    get_cache_performance_stats,
    get_incremental_update_stats,
    get_pattern_storage_stats,
    load_patterns_from_database,
    should_refresh_patterns,
    store_verb_patterns_to_database,
)


class PatternAnalyzer(PatternAnalysisMixin):
    """Enhanced pattern analysis system for banking transactions"""

    def __init__(self):
        self.db = DatabaseManager()
        self.patterns_cache = {}  # Keep for backward compatibility, but prefer database storage
        self.bank_accounts_cache = None

        # Initialize persistent cache
        self.persistent_cache = get_pattern_cache(self.db)

    def get_bank_accounts(self) -> dict[str, dict]:
        """Get bank account lookup data with caching"""
        if self.bank_accounts_cache is None:
            bank_accounts = self.db.get_bank_account_lookups()
            self.bank_accounts_cache = {}

            for account in bank_accounts:
                key = f"{account['administration']}_{account['Account']}".lower()
                self.bank_accounts_cache[key] = {
                    "iban": account["rekeningNummer"],
                    "account": account["Account"],
                    "administration": account["administration"],
                }

        return self.bank_accounts_cache

    def is_bank_account(self, account_number: str, administration: str) -> bool:
        """Check if an account number is a bank account"""
        if not account_number:
            return False

        bank_accounts = self.get_bank_accounts()
        key = f"{administration}_{account_number}".lower()
        return key in bank_accounts

    def get_filtered_patterns(
        self,
        administration: str,
        reference_number: str | None = None,
        debet_account: str | None = None,
        credit_account: str | None = None,
    ) -> dict[str, Any]:
        """
        Get patterns with optional filtering — uses persistent cache with fallback to analysis.

        REQ-PAT-002: Filter patterns by Administration, ReferenceNumber, Debet/Credit values, and Date
        REQ-PAT-006: Implement pattern caching for performance - PERSISTENT CACHE
        """
        # Try persistent cache first (multi-level: memory -> database -> file)
        cached_patterns = self.persistent_cache.get_patterns(
            administration, reference_number, debet_account, credit_account
        )

        if cached_patterns:
            return cached_patterns

        # Cache miss - analyze patterns and store in persistent cache
        print(f"🔍 Cache miss - analyzing patterns for {administration}")
        patterns = self.analyze_historical_patterns(
            administration, reference_number, debet_account, credit_account
        )

        # Store in persistent cache for future use
        self.persistent_cache.store_patterns(
            administration, patterns, reference_number, debet_account, credit_account
        )

        # Also store in legacy memory cache for backward compatibility
        cache_key = build_cache_key(
            administration, reference_number, debet_account, credit_account
        )
        self.patterns_cache[cache_key] = patterns

        return patterns

    def get_pattern_summary(self, administration: str) -> dict[str, Any]:
        """Get a summary of patterns for an administration"""
        patterns = self.get_filtered_patterns(administration)

        return {
            "administration": administration,
            "total_patterns": patterns["patterns_discovered"],
            "statistics": patterns["statistics"],
            "date_range": patterns["date_range"],
            "analysis_date": patterns["analysis_date"],
            "pattern_types": {
                "debet": len(patterns["debet_patterns"]),
                "credit": len(patterns["credit_patterns"]),
                "reference": len(patterns["reference_patterns"]),
            },
            "storage_stats": get_pattern_storage_stats(self.db, administration),
        }

    def get_cache_performance_stats(self, administration: str) -> dict[str, Any]:
        """Get comprehensive cache performance statistics"""
        return get_cache_performance_stats(
            self.db, administration, self.persistent_cache
        )

    def get_pattern_storage_stats(self, administration: str) -> dict[str, Any]:
        """Get statistics about pattern storage performance"""
        return get_pattern_storage_stats(self.db, administration)

    def get_incremental_update_stats(self, administration: str) -> dict[str, Any]:
        """Get statistics about incremental pattern updates"""
        return get_incremental_update_stats(self.db, administration)

    # =========================================================================
    # Private helper methods (thin wrappers for backward compatibility)
    # =========================================================================

    def _extract_verb_from_description(
        self, description: str, reference_number: str
    ) -> str | None:
        """Extract verb from description - delegates to pattern_detection module"""
        return extract_verb_from_description(description, reference_number)

    def _extract_compound_verb_from_description(
        self, description: str, reference_number: str
    ) -> str | None:
        """Extract compound verb - delegates to pattern_detection module"""
        return extract_compound_verb_from_description(description, reference_number)

    def _extract_company_name(self, description: str) -> str | None:
        """Extract company name - delegates to pattern_detection module"""
        return extract_company_name(description)

    def _extract_reference_number_from_description(
        self, description: str
    ) -> str | None:
        """Extract reference number - delegates to pattern_detection module"""
        return extract_reference_number_from_description(description)

    def _is_valid_verb(self, verb: str) -> bool:
        """Validate verb - delegates to pattern_detection module"""
        return is_valid_verb(verb)

    def _extract_keywords(self, description: str) -> list[str]:
        """Extract keywords - delegates to pattern_detection module"""
        return extract_keywords(description)

    def _analyze_debet_patterns(
        self, transactions: list[dict], administration: str
    ) -> dict[str, Any]:
        """Analyze debet patterns - delegates to pattern_detection module"""
        return analyze_debet_patterns(
            transactions, administration, self.is_bank_account
        )

    def _analyze_credit_patterns(
        self, transactions: list[dict], administration: str
    ) -> dict[str, Any]:
        """Analyze credit patterns - delegates to pattern_detection module"""
        return analyze_credit_patterns(
            transactions, administration, self.is_bank_account
        )

    def _analyze_reference_patterns(
        self, transactions: list[dict], administration: str
    ) -> dict[str, Any]:
        """Analyze reference patterns - delegates to pattern_detection module"""
        return analyze_reference_patterns(
            transactions, administration, self.is_bank_account
        )

    def _generate_pattern_statistics(
        self,
        transactions: list[dict],
        debet_patterns: dict,
        credit_patterns: dict,
        reference_patterns: dict,
    ) -> dict[str, Any]:
        """Generate statistics - delegates to pattern_scoring module"""
        return generate_pattern_statistics(
            transactions,
            debet_patterns,
            credit_patterns,
            reference_patterns,
            self.is_bank_account,
        )

    def _calculate_statistics_from_db_patterns(
        self, debet_patterns: dict, credit_patterns: dict, reference_patterns: dict
    ) -> dict:
        """Calculate stats from DB patterns - delegates to pattern_scoring module"""
        return calculate_statistics_from_db_patterns(
            debet_patterns, credit_patterns, reference_patterns
        )

    def _resolve_pattern_conflicts(
        self,
        matching_patterns: list[tuple[str, dict]],
        transaction: dict,
        administration: str,
    ) -> tuple[str, dict] | None:
        """Resolve pattern conflicts - delegates to pattern_scoring module"""
        return resolve_pattern_conflicts(
            matching_patterns, transaction, administration, self.is_bank_account
        )

    def _store_verb_patterns_to_database(
        self,
        administration: str,
        verb_patterns: dict,
        analysis_metadata: dict,
        is_incremental: bool = False,
    ):
        """Store patterns to DB - delegates to pattern_storage module"""
        store_verb_patterns_to_database(
            self.db, administration, verb_patterns, analysis_metadata, is_incremental
        )

    def _load_patterns_from_database(self, administration: str) -> dict[str, Any]:
        """Load patterns from DB - delegates to pattern_storage module"""
        return load_patterns_from_database(self.db, administration)

    def _should_refresh_patterns(self, administration: str) -> bool:
        """Check refresh needed - delegates to pattern_storage module"""
        return should_refresh_patterns(self.db, administration)

    def _build_cache_key(
        self,
        administration: str,
        reference_number: str | None = None,
        debet_account: str | None = None,
        credit_account: str | None = None,
    ) -> str:
        """Build cache key - delegates to pattern_storage module"""
        return build_cache_key(
            administration, reference_number, debet_account, credit_account
        )
