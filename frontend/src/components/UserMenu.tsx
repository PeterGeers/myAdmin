/**
 * User Menu Component
 * 
 * Displays user information with a popover showing detailed credentials.
 * Shows user name/email with roles and tenant information in a dropdown.
 */

import React, { useState } from 'react';
import {
  Box,
  Button,
  HStack,
  VStack,
  Text,
  Popover,
  PopoverTrigger,
  PopoverContent,
  PopoverHeader,
  PopoverBody,
  PopoverArrow,
  PopoverCloseButton,
  Badge,
  Divider
} from '@chakra-ui/react';
import { ChevronDownIcon } from '@chakra-ui/icons';
import { useAuth } from '../context/AuthContext';
import { useTenant } from '../context/TenantContext';
import EnvironmentIndicator from './EnvironmentIndicator';
import SignOutDialog from './SignOutDialog';

/**
 * Props for UserMenu
 */
interface UserMenuProps {
  onLogout: () => void;
  onSettings?: () => void;
}

/**
 * User Menu Component
 * 
 * Displays a button with user name/email that opens a popover with detailed info.
 */
export default function UserMenu({ onLogout, onSettings }: UserMenuProps) {
  const { user, logoutEverywhere } = useAuth();
  const { currentTenant, availableTenants } = useTenant();
  const [signOutOpen, setSignOutOpen] = useState(false);

  if (!user) {
    return null;
  }

  /** Sign out of this device only — the everyday action (session-scoped `logout`). */
  const handleSignOutHere = (): void => {
    setSignOutOpen(false);
    onLogout();
  };

  /** GlobalSignOut — the lost-device escape hatch (every session of this user). */
  const handleLogoutEverywhere = async (): Promise<void> => {
    setSignOutOpen(false);
    await logoutEverywhere?.();
  };

  // Get display name (prefer name, then email, then username)
  const displayName = user.name || user.email || user.username;

  return (
    <>
    <Popover placement="bottom-end">
      <PopoverTrigger>
        <Button
          size="sm"
          variant="ghost"
          colorScheme="orange"
          rightIcon={<ChevronDownIcon />}
          _hover={{ bg: 'gray.700' }}
        >
          <Text color="gray.300">{displayName}</Text>
        </Button>
      </PopoverTrigger>
      <PopoverContent bg="gray.800" borderColor="orange.500" color="white" width="320px">
        <PopoverArrow bg="gray.800" />
        <PopoverCloseButton />
        <PopoverHeader borderColor="gray.700" fontWeight="bold" color="orange.400">
          User Information
        </PopoverHeader>
        <PopoverBody>
          <VStack align="stretch" spacing={3}>
            {/* Environment — resolver-derived (always rendered, never a stale prop). */}
            <Box>
              <Text fontSize="xs" color="gray.500" mb={1}>Environment</Text>
              <EnvironmentIndicator variant="compact" />
            </Box>

            <Divider borderColor="gray.700" />

            {/* Name */}
            {user.name && (
              <Box>
                <Text fontSize="xs" color="gray.500" mb={1}>Name</Text>
                <Text fontSize="sm" color="gray.300">{user.name}</Text>
              </Box>
            )}

            {/* Email */}
            <Box>
              <Text fontSize="xs" color="gray.500" mb={1}>Email</Text>
              <Text fontSize="sm" color="gray.300">{user.email || 'N/A'}</Text>
            </Box>

            {/* Username (only show if different from email) */}
            {user.username !== user.email && (
              <Box>
                <Text fontSize="xs" color="gray.500" mb={1}>User ID</Text>
                <Text fontSize="xs" color="gray.400" fontFamily="mono">{user.username}</Text>
              </Box>
            )}

            <Divider borderColor="gray.700" />

            {/* Roles */}
            <Box>
              <Text fontSize="xs" color="gray.500" mb={2}>Roles</Text>
              <HStack spacing={1} flexWrap="wrap">
                {user.roles && user.roles.length > 0 ? (
                  user.roles.map((role) => (
                    <Badge
                      key={role}
                      colorScheme="blue"
                      fontSize="xs"
                      mb={1}
                    >
                      {role}
                    </Badge>
                  ))
                ) : (
                  <Text fontSize="sm" color="gray.500">No roles assigned</Text>
                )}
              </HStack>
            </Box>

            <Divider borderColor="gray.700" />

            {/* Tenants */}
            <Box>
              <Text fontSize="xs" color="gray.500" mb={2}>Tenants</Text>
              {availableTenants && availableTenants.length > 0 ? (
                <VStack align="stretch" spacing={1}>
                  {availableTenants.map((tenant) => (
                    <HStack key={tenant} spacing={2}>
                      <Badge
                        colorScheme={tenant === currentTenant ? 'orange' : 'gray'}
                        fontSize="xs"
                      >
                        {tenant}
                      </Badge>
                      {tenant === currentTenant && (
                        <Text fontSize="xs" color="orange.400">(current)</Text>
                      )}
                    </HStack>
                  ))}
                </VStack>
              ) : (
                <Text fontSize="sm" color="gray.500">No tenants assigned</Text>
              )}
            </Box>

            <Divider borderColor="gray.700" />

            {/* Settings Button */}
            {onSettings && (
              <Button
                size="sm"
                colorScheme="gray"
                variant="ghost"
                onClick={onSettings}
                width="full"
                justifyContent="flex-start"
              >
                ⚙️ Settings
              </Button>
            )}

            {/* Logout — ONE entry. The scope choice (this device vs every device) lives in the
                confirm step, so the menu does not carry a second, rarely-used logout line
                (REQ5.1 as revised: "distinct choice", not "distinct action"). */}
            <Button
              size="sm"
              colorScheme="orange"
              variant="outline"
              onClick={() => setSignOutOpen(true)}
              width="full"
              data-testid="sign-out"
            >
              Logout
            </Button>
          </VStack>
        </PopoverBody>
      </PopoverContent>
    </Popover>

    <SignOutDialog
      isOpen={signOutOpen}
      onClose={() => setSignOutOpen(false)}
      onSignOutHere={handleSignOutHere}
      onLogoutEverywhere={handleLogoutEverywhere}
    />
    </>
  );
}
