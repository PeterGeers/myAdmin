"""Cognito GROUP (role) management ops — the group half of CognitoService.

Extracted verbatim from ``services/cognito_service.py``
(code-quality-fixes-2026-12-03 task 22): the module was 800 lines and the group
ops are a cohesive, self-contained concern (assign/remove a role, list groups /
a user's groups, create/update/delete a group, count a group's users). They reach
the boto3 client and the pool resolver through ``self`` (``self.client`` /
``self.resolve_pool_id``), which the composed :class:`CognitoService` supplies — so
this mixin carries no state of its own.
"""

import logging

from botocore.exceptions import ClientError

logger = logging.getLogger(__name__)


class CognitoGroupOpsMixin:
    """Group (role) management ops, composed into :class:`CognitoService`."""

    # ========================================================================
    # Group (Role) Management Methods
    # ========================================================================

    def assign_role(
        self, username: str, role: str, user_pool_id: str | None = None
    ) -> bool:
        """
        Assign role (group) to user

        Args:
            username: Username (email)
            role: Role name (Cognito group name)
            user_pool_id: Optional explicit pool id (else resolved per user)

        Returns:
            True if successful
        """
        try:
            pool_id = self.resolve_pool_id(username=username, user_pool_id=user_pool_id)
            self.client.admin_add_user_to_group(
                UserPoolId=pool_id, Username=username, GroupName=role
            )
            logger.info(f"Role {role} assigned to user {username}")
            return True
        except ClientError as e:
            logger.error(f"Failed to assign role {role} to user {username}: {e}")
            raise

    def remove_role(
        self, username: str, role: str, user_pool_id: str | None = None
    ) -> bool:
        """
        Remove role (group) from user

        Args:
            username: Username (email)
            role: Role name (Cognito group name)
            user_pool_id: Optional explicit pool id (else resolved per user)

        Returns:
            True if successful
        """
        try:
            pool_id = self.resolve_pool_id(username=username, user_pool_id=user_pool_id)
            self.client.admin_remove_user_from_group(
                UserPoolId=pool_id, Username=username, GroupName=role
            )
            logger.info(f"Role {role} removed from user {username}")
            return True
        except ClientError as e:
            logger.error(f"Failed to remove role {role} from user {username}: {e}")
            raise

    def list_user_groups(
        self, username: str, user_pool_id: str | None = None
    ) -> list[str]:
        """
        Get list of groups (roles) for a user

        Args:
            username: Username (email)
            user_pool_id: Optional explicit pool id (else resolved per user)

        Returns:
            List of group names
        """
        try:
            pool_id = self.resolve_pool_id(username=username, user_pool_id=user_pool_id)
            response = self.client.admin_list_groups_for_user(
                UserPoolId=pool_id, Username=username
            )
            return [group["GroupName"] for group in response.get("Groups", [])]
        except ClientError as e:
            logger.error(f"Failed to list groups for user {username}: {e}")
            raise

    def list_groups(
        self, limit: int = 60, user_pool_id: str | None = None
    ) -> list[dict]:
        """
        List all Cognito groups (roles)

        Args:
            limit: Maximum number of groups to return per page
            user_pool_id: Pool id to list from (no username to resolve by, so a
                caller passes the resolved pool id, e.g. from token mode)

        Returns:
            List of group dictionaries
        """
        try:
            pool_id = self.resolve_pool_id(user_pool_id=user_pool_id)
            groups = []
            next_token = None

            while True:
                params = {"UserPoolId": pool_id, "Limit": limit}

                if next_token:
                    params["NextToken"] = next_token

                response = self.client.list_groups(**params)
                groups.extend(response.get("Groups", []))

                next_token = response.get("NextToken")
                if not next_token:
                    break

            return groups

        except ClientError as e:
            logger.error(f"Failed to list groups: {e}")
            raise

    def create_group(
        self, name: str, description: str = "", user_pool_id: str | None = None
    ) -> dict:
        """
        Create a new Cognito group (role)

        Args:
            name: Group name
            description: Group description
            user_pool_id: Pool id to create the group in (no username to resolve by)

        Returns:
            Dict with group information
        """
        try:
            pool_id = self.resolve_pool_id(user_pool_id=user_pool_id)
            response = self.client.create_group(
                UserPoolId=pool_id, GroupName=name, Description=description
            )
            logger.info(f"Group {name} created successfully")
            return response["Group"]
        except ClientError as e:
            logger.error(f"Failed to create group {name}: {e}")
            raise

    def update_group(
        self,
        name: str,
        description: str | None = None,
        precedence: int | None = None,
        user_pool_id: str | None = None,
    ) -> dict:
        """
        Update Cognito group (role)

        Args:
            name: Group name
            description: New description
            precedence: New precedence value
            user_pool_id: Pool id the group lives in (no username to resolve by)

        Returns:
            Dict with updated group information
        """
        try:
            pool_id = self.resolve_pool_id(user_pool_id=user_pool_id)
            params = {"UserPoolId": pool_id, "GroupName": name}

            if description is not None:
                params["Description"] = description

            if precedence is not None:
                params["Precedence"] = precedence

            response = self.client.update_group(**params)
            logger.info(f"Group {name} updated successfully")
            return response["Group"]
        except ClientError as e:
            logger.error(f"Failed to update group {name}: {e}")
            raise

    def delete_group(self, name: str, user_pool_id: str | None = None) -> bool:
        """
        Delete Cognito group (role)

        Args:
            name: Group name
            user_pool_id: Pool id the group lives in (no username to resolve by)

        Returns:
            True if successful
        """
        try:
            pool_id = self.resolve_pool_id(user_pool_id=user_pool_id)
            self.client.delete_group(UserPoolId=pool_id, GroupName=name)
            logger.info(f"Group {name} deleted successfully")
            return True
        except ClientError as e:
            logger.error(f"Failed to delete group {name}: {e}")
            raise

    def get_group_user_count(
        self, group_name: str, user_pool_id: str | None = None
    ) -> int:
        """
        Get number of users in a group

        Args:
            group_name: Group name
            user_pool_id: Pool id the group lives in (no username to resolve by)

        Returns:
            Number of users in the group
        """
        try:
            pool_id = self.resolve_pool_id(user_pool_id=user_pool_id)
            response = self.client.list_users_in_group(
                UserPoolId=pool_id, GroupName=group_name, Limit=60
            )
            return len(response.get("Users", []))
        except ClientError as e:
            logger.error(f"Failed to get user count for group {group_name}: {e}")
            return 0
