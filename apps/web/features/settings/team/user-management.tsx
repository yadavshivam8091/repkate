"use client";

import { ME_KEY } from "@/lib/hooks/queries";

import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Copy,
  Filter,
  Info,
  Mail,
  MoreVertical,
  Plus,
  RefreshCw,
  Search,
  Send,
  Shield,
  SlidersHorizontal,
  UserCog,
  Users,
  UserRoundPlus,
  X,
} from "lucide-react";
import { toast } from "sonner";

import {
  createInvitation,
  createRole,
  getAuthMetadata,
  getCurrentUser,
  listMembers,
  listPermissions,
  listRoles,
  resendInvitation,
  updateMember,
  type AuthMetadataOut,
  type InvitationDeliveryOut,
  type MemberDirectoryOut,
  type MembershipStatus,
  type PermissionOut,
  type RoleOut,
} from "@/lib/api/user-management";
import { MEMBER_STATUS_META, statusMeta } from "@/lib/status";
import { cn } from "@/lib/utils";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { EmptyState, PageLoading } from "@/components/ui/async-states";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuSub,
  DropdownMenuSubContent,
  DropdownMenuSubTrigger,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { MetaItem } from "@/components/ui/meta-row";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { StatusChip } from "@/components/ui/status-chip";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Textarea } from "@/components/ui/textarea";
import { SearchField } from "@/components/ui/search-field";

type RoleOption = {
  id: string;
  key: string;
  label: string;
  description: string;
};

type RoleChange = {
  member: MemberDirectoryOut;
  roleId: string;
} | null;

type StatusChange = {
  member: MemberDirectoryOut;
  status: Exclude<MembershipStatus, "invited">;
} | null;

const ACTIVE_STATUS = "active";
const INACTIVE_STATUS = "suspended";
const HIDDEN_PERMISSION_KEYS = new Set(["profile:login"]);

export function UserManagementSettings() {
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const [roleFilter, setRoleFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");
  const [inviteOpen, setInviteOpen] = useState(false);
  const [rolesOpen, setRolesOpen] = useState(false);
  const [createRoleOpen, setCreateRoleOpen] = useState(false);
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRoleId, setInviteRoleId] = useState("");
  const [latestInvite, setLatestInvite] =
    useState<InvitationDeliveryOut | null>(null);
  const [roleChange, setRoleChange] = useState<RoleChange>(null);
  const [statusChange, setStatusChange] = useState<StatusChange>(null);
  const [newRoleName, setNewRoleName] = useState("");
  const [newRoleDescription, setNewRoleDescription] = useState("");
  const [selectedPermissionKeys, setSelectedPermissionKeys] = useState<
    string[]
  >([]);

  const meQuery = useQuery({
    queryKey: ME_KEY,
    queryFn: getCurrentUser,
  });
  const metadataQuery = useQuery({
    queryKey: ["user-management", "metadata"],
    queryFn: getAuthMetadata,
  });
  const membersQuery = useQuery({
    queryKey: ["user-management", "members"],
    queryFn: listMembers,
  });
  const permissionsQuery = useQuery({
    queryKey: ["user-management", "permissions"],
    queryFn: listPermissions,
    enabled: rolesOpen || createRoleOpen,
  });
  const rolesQuery = useQuery({
    queryKey: ["user-management", "roles"],
    queryFn: listRoles,
    enabled: rolesOpen,
  });

  const me = meQuery.data;
  const metadata = metadataQuery.data;
  const roleOptions = useMemo(() => buildRoleOptions(metadata), [metadata]);
  const invitationRoleOptions = useMemo(
    () => buildRoleOptionsFromItems(metadata?.invitation_roles ?? []),
    [metadata],
  );
  const currentPermissions = new Set(me?.permissions ?? []);
  const currentUserRoleKey = me?.membership.role_key ?? "member";
  const canInviteMembers = currentPermissions.has("member:invite");
  const canUpdateMembers = currentPermissions.has("member:update");
  const canViewRoles = currentPermissions.has("role:view");
  const canCreateRoles = currentPermissions.has("role:create");
  const canManageTeam = canInviteMembers || canUpdateMembers;
  const canManageRoles = canViewRoles || canCreateRoles;

  useEffect(() => {
    if (!inviteRoleId && invitationRoleOptions[0]) {
      setInviteRoleId(invitationRoleOptions[0].id);
    }
  }, [inviteRoleId, invitationRoleOptions]);

  const selectedInviteRole = invitationRoleOptions.find(
    (role) => role.id === inviteRoleId,
  );

  const inviteMutation = useMutation({
    mutationFn: () =>
      createInvitation({
        email: inviteEmail,
        role_id: inviteRoleId || null,
      }),
    onSuccess: (result) => {
      setLatestInvite(result);
      setInviteEmail("");
      setInviteOpen(false);
      toast.success(
        result.email_delivery_id ? "Invitation sent" : "Invitation created",
      );
      void queryClient.invalidateQueries({
        queryKey: ["user-management", "members"],
      });
    },
    onError: () => toast.error("Failed to send invitation"),
  });

  const resendMutation = useMutation({
    mutationFn: (email: string) => resendInvitation(email),
    onSuccess: (result) => {
      setLatestInvite(result);
      toast.success("Invitation resent");
    },
    onError: () => toast.error("Failed to resend invitation"),
  });

  const roleMutation = useMutation({
    mutationFn: ({ member, roleId }: Exclude<RoleChange, null>) =>
      updateMember(member.membership_id, { role_id: roleId }),
    onSuccess: () => {
      setRoleChange(null);
      toast.success("Role updated");
      void queryClient.invalidateQueries({
        queryKey: ["user-management", "members"],
      });
    },
    onError: () => toast.error("Failed to update role"),
  });

  const statusMutation = useMutation({
    mutationFn: ({ member, status }: Exclude<StatusChange, null>) =>
      updateMember(member.membership_id, { status }),
    onSuccess: () => {
      setStatusChange(null);
      toast.success("Member status updated");
      void queryClient.invalidateQueries({
        queryKey: ["user-management", "members"],
      });
    },
    onError: () => toast.error("Failed to update member status"),
  });

  const createRoleMutation = useMutation({
    mutationFn: () =>
      createRole({
        name: newRoleName,
        description: newRoleDescription,
        permission_keys: selectedPermissionKeys,
      }),
    onSuccess: () => {
      setCreateRoleOpen(false);
      setNewRoleName("");
      setNewRoleDescription("");
      setSelectedPermissionKeys([]);
      toast.success("Custom role created");
      void queryClient.invalidateQueries({
        queryKey: ["user-management", "metadata"],
      });
      void queryClient.invalidateQueries({
        queryKey: ["user-management", "roles"],
      });
    },
    onError: () => toast.error("Failed to create role"),
  });

  const members = membersQuery.data ?? [];
  const filteredMembers = members.filter((member) => {
    const query = search.trim().toLowerCase();
    const memberName = memberDisplayName(member).toLowerCase();
    const email = member.email?.toLowerCase() ?? "";
    const matchesSearch =
      !query || memberName.includes(query) || email.includes(query);
    const matchesRole =
      roleFilter === "all" ||
      roleKey(member) === roleFilter ||
      member.role_id === roleFilter;
    const matchesStatus =
      statusFilter === "all" || member.status === statusFilter;
    return matchesSearch && matchesRole && matchesStatus;
  });
  const visibleEntryCount = filteredMembers.length;
  const firstVisibleEntry = visibleEntryCount > 0 ? 1 : 0;

  const permissionGroups = groupPermissions(permissionsQuery.data ?? []);

  return (
    // The same centred column as the other settings tabs, 25% wider: 48rem is
    // the right width for a form, and a five-column member table needs more
    // than that. Not an arbitrary number — 60rem is exactly 48 × 1.25, so the
    // two columns stay visibly related instead of one looking full-bleed.
    <div className="mx-auto flex w-full max-w-[60rem] flex-col gap-5 text-on-surface">
      {latestInvite ? (
        <InviteSuccessBanner
          invitation={latestInvite}
          roleLabel={roleLabel(roleOptions, latestInvite.invitation.role_id)}
          onCopy={() => copyInviteLink(latestInvite)}
          onClose={() => setLatestInvite(null)}
        />
      ) : null}

      {!canManageTeam ? <ViewOnlyNotice /> : null}

      {/* The double frame the workflow pages and the other settings cards use:
          a white bordered FRAME carrying the header and the actions, holding a
          grey inset PANEL that carries the content. */}
      <div className="card-raised flex flex-col rounded-xl border border-outline-variant bg-card p-2.5">
        <div className="flex flex-col gap-4 px-3.5 pb-3 pt-2.5 md:flex-row md:items-end md:justify-between">
          <div className="space-y-1">
            <div className="flex items-center gap-2.5">
              {/* Same glyph tile the other settings sections carry, so Team does
                not read as a different screen. */}
              <span className="flex size-7 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground">
                <Users className="size-4" />
              </span>
              <h2 className="ui-panel-title">
                {canManageTeam ? "Team Access" : "Team Members"}
              </h2>
            </div>
            <p className="text-body-sm text-on-surface-variant">
              {canManageTeam
                ? "Manage your team members and their permission levels."
                : "View active members in your organization."}
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            {canManageRoles ? (
              <Button variant="outline" onClick={() => setRolesOpen(true)}>
                <UserCog />
                Manage Roles
              </Button>
            ) : null}
            <Button
              disabled={!canInviteMembers}
              onClick={() => setInviteOpen(true)}
              className={!canInviteMembers ? "opacity-60" : undefined}
            >
              <UserRoundPlus />
              Invite Teammate
            </Button>
          </div>
        </div>

        <div className="flex flex-col gap-4 rounded-lg bg-surface-container p-3">
          {/* Three tiles, not the reference's four: "Seats used 35/50" needs a seat
          limit, and no plan/seat field exists on the account. Counting members
          we already fetched is free; inventing a denominator is not. */}
          <div className="grid gap-3 sm:grid-cols-3">
            <TeamStat label="Total members" value={members.length} />
            <TeamStat
              label="Active"
              value={members.filter((m) => m.status === "active").length}
            />
            <TeamStat
              label="Pending invites"
              value={members.filter((m) => m.status === "invited").length}
              tone="warning"
            />
          </div>

          <div className="flex flex-col gap-4">
            <Card className="overflow-hidden rounded-lg border-outline-variant shadow-sm">
              <CardContent className="flex flex-col p-0">
                <div className="flex flex-col gap-3 border-b border-outline-variant p-4 sm:flex-row sm:items-center sm:justify-between">
                  <SearchField
                    value={search}
                    onChange={setSearch}
                    placeholder="Search members…"
                    className="w-full sm:max-w-sm"
                  />
                  <div className="flex gap-2">
                    <Select value={roleFilter} onValueChange={setRoleFilter}>
                      <SelectTrigger className="w-[150px]">
                        <SlidersHorizontal className="size-4" />
                        <SelectValue placeholder="Role" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="all">All roles</SelectItem>
                        {roleOptions.map((role) => (
                          <SelectItem key={role.id} value={role.key}>
                            {role.label}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                    <Select
                      value={statusFilter}
                      onValueChange={setStatusFilter}
                    >
                      <SelectTrigger className="w-[140px]">
                        <Filter className="size-4" />
                        <SelectValue placeholder="Status" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="all">All status</SelectItem>
                        <SelectItem value="active">Active</SelectItem>
                        <SelectItem value="invited">Invited</SelectItem>
                        <SelectItem value="suspended">Inactive</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                </div>

                <div className="hidden min-w-0 md:block">
                  <Table className="w-full table-fixed">
                    <TableHeader>
                      <TableRow className="bg-surface-container-low hover:bg-surface-container-low">
                        <TableHead className="h-9 w-[28%]">Member</TableHead>
                        <TableHead className="h-9 w-[22%]">Role</TableHead>
                        <TableHead className="h-9 w-[14%]">Status</TableHead>
                        <TableHead className="h-9 w-[26%]">Access</TableHead>
                        <TableHead className="h-9 w-[10%] text-right">
                          Actions
                        </TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {filteredMembers.map((member) => (
                        <MemberRow
                          key={member.membership_id}
                          member={member}
                          meUserId={me?.id}
                          roleOptions={roleOptions}
                          canManageTeam={canManageTeam}
                          canUpdateMembers={canUpdateMembers}
                          currentUserRoleKey={currentUserRoleKey}
                          onRoleChange={(roleId) =>
                            setRoleChange({ member, roleId })
                          }
                          onStatusChange={(status) =>
                            setStatusChange({ member, status })
                          }
                          onResend={
                            member.email
                              ? () =>
                                  resendMutation.mutate(member.email as string)
                              : undefined
                          }
                        />
                      ))}
                    </TableBody>
                  </Table>
                </div>

                <div className="divide-y divide-outline-variant md:hidden">
                  {filteredMembers.map((member) => (
                    <MemberMobileRow
                      key={member.membership_id}
                      member={member}
                      roleOptions={roleOptions}
                      canManageTeam={canManageTeam}
                      canUpdateMembers={canUpdateMembers}
                      onRoleChange={(roleId) =>
                        setRoleChange({ member, roleId })
                      }
                      onStatusChange={(status) =>
                        setStatusChange({ member, status })
                      }
                    />
                  ))}
                </div>

                {membersQuery.isLoading ? (
                  <PageLoading className="p-8" />
                ) : null}
                {!membersQuery.isLoading && filteredMembers.length === 0 ? (
                  <EmptyState title="No members match the current filters." />
                ) : null}
                {!membersQuery.isLoading ? (
                  <div className="mt-auto flex items-center justify-between gap-4 border-t border-outline-variant bg-surface-container-lowest px-4 py-4 text-body-sm text-on-surface-variant">
                    <span>
                      Showing {firstVisibleEntry} to {visibleEntryCount} of{" "}
                      {members.length} entries
                    </span>
                    <div className="flex items-center gap-2">
                      <Button variant="ghost" size="icon-sm" disabled>
                        <ChevronLeft />
                        <span className="sr-only">Previous page</span>
                      </Button>
                      <Button variant="ghost" size="icon-sm" disabled>
                        <ChevronRight />
                        <span className="sr-only">Next page</span>
                      </Button>
                    </div>
                  </div>
                ) : null}
              </CardContent>
            </Card>

            {canManageTeam ? (
              <aside className="flex flex-col gap-3">
                <RoleGuide roles={roleOptions} />
                <Card className="rounded-lg border-outline-variant bg-surface-container-low shadow-sm">
                  <CardContent className="flex gap-2.5 p-4 text-xs text-on-surface-variant">
                    <Shield className="mt-0.5 size-4 shrink-0 text-on-surface-variant" />
                    <p>
                      All invitations expire after 7 days. Review role access
                      before granting admin permissions.
                    </p>
                  </CardContent>
                </Card>
              </aside>
            ) : null}
          </div>
        </div>
      </div>

      <InviteDialog
        open={inviteOpen}
        onOpenChange={setInviteOpen}
        email={inviteEmail}
        onEmailChange={setInviteEmail}
        roles={invitationRoleOptions}
        selectedRoleId={inviteRoleId}
        onRoleChange={setInviteRoleId}
        selectedRole={selectedInviteRole}
        isPending={inviteMutation.isPending}
        onSubmit={() => inviteMutation.mutate()}
      />

      <ManageRolesDialog
        open={rolesOpen}
        onOpenChange={setRolesOpen}
        roles={rolesQuery.data ?? []}
        permissions={permissionsQuery.data ?? []}
        isLoading={rolesQuery.isLoading}
        canCreateRole={canCreateRoles}
        onCreateRole={() => {
          setRolesOpen(false);
          setCreateRoleOpen(true);
        }}
      />

      <CreateRoleDialog
        open={createRoleOpen}
        onOpenChange={setCreateRoleOpen}
        roleName={newRoleName}
        roleDescription={newRoleDescription}
        onRoleNameChange={setNewRoleName}
        onRoleDescriptionChange={setNewRoleDescription}
        permissionGroups={permissionGroups}
        selectedPermissionKeys={selectedPermissionKeys}
        onTogglePermission={(key) => {
          setSelectedPermissionKeys((current) =>
            current.includes(key)
              ? current.filter((item) => item !== key)
              : [...current, key],
          );
        }}
        isLoading={permissionsQuery.isLoading}
        isPending={createRoleMutation.isPending}
        onSubmit={() => createRoleMutation.mutate()}
      />

      <AlertDialog
        open={Boolean(roleChange)}
        onOpenChange={(open) => !open && setRoleChange(null)}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Change role?</AlertDialogTitle>
            <AlertDialogDescription>
              {roleChange
                ? `Change ${memberDisplayName(roleChange.member)} to ${roleLabel(roleOptions, roleChange.roleId)}? This will take effect immediately.`
                : null}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={roleMutation.isPending}>
              Cancel
            </AlertDialogCancel>
            <AlertDialogAction
              disabled={!roleChange || roleMutation.isPending}
              onClick={() => {
                if (roleChange) roleMutation.mutate(roleChange);
              }}
            >
              Confirm change
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      <AlertDialog
        open={Boolean(statusChange)}
        onOpenChange={(open) => !open && setStatusChange(null)}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>
              {statusChange?.status === INACTIVE_STATUS
                ? "Deactivate member?"
                : "Activate member?"}
            </AlertDialogTitle>
            <AlertDialogDescription>
              {statusChange
                ? `${memberDisplayName(statusChange.member)} will become ${statusLabel(statusChange.status).toLowerCase()}.`
                : null}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={statusMutation.isPending}>
              Cancel
            </AlertDialogCancel>
            <AlertDialogAction
              variant={
                statusChange?.status === INACTIVE_STATUS
                  ? "destructive"
                  : "default"
              }
              disabled={!statusChange || statusMutation.isPending}
              onClick={() => {
                if (statusChange) statusMutation.mutate(statusChange);
              }}
            >
              Confirm
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}

/** One team count. Same shell as the dashboard KPI card's inset panel, at the
 *  size a three-up row wants. */
function TeamStat({
  label,
  value,
  tone = "neutral",
}: {
  label: string;
  value: number;
  tone?: "neutral" | "warning";
}) {
  return (
    <div className="card-raised flex flex-col rounded-xl border border-outline-variant bg-card p-2">
      <div className="flex flex-col gap-1 rounded-lg bg-surface-container px-3.5 py-2.5">
        <span className="ui-label">{label}</span>
        <span
          className={cn(
            "text-xl font-bold tabular-nums",
            tone === "warning" && value > 0
              ? "text-amber-600 dark:text-amber-500"
              : "text-on-surface",
          )}
        >
          {value}
        </span>
      </div>
    </div>
  );
}

function InviteSuccessBanner({
  invitation,
  roleLabel,
  onCopy,
  onClose,
}: {
  invitation: InvitationDeliveryOut;
  roleLabel: string;
  onCopy: () => void;
  onClose: () => void;
}) {
  return (
    <Card className="rounded-lg border-outline-variant shadow-sm">
      <CardContent className="flex items-center gap-4 p-5">
        <div className="flex size-10 shrink-0 items-center justify-center rounded-full bg-primary/10 text-primary">
          <CheckCircle2 className="size-5" />
        </div>
        <div className="min-w-0 flex-1">
          <p className="truncate text-title-lg">
            Invite sent to {invitation.invitation.email}
          </p>
          <p className="text-body-base text-on-surface-variant">
            They will receive an email shortly. Role: {roleLabel}
          </p>
        </div>
        <Button variant="ghost" onClick={onCopy}>
          <Copy />
          Copy Link
        </Button>
        <Button variant="ghost" size="icon" onClick={onClose}>
          <X />
          <span className="sr-only">Dismiss</span>
        </Button>
      </CardContent>
    </Card>
  );
}

function ViewOnlyNotice() {
  return (
    <Card className="rounded-lg border-outline-variant bg-surface-container-low shadow-sm">
      <CardContent className="flex gap-3 p-4">
        <Info className="mt-0.5 size-5 shrink-0 text-on-surface-variant" />
        <div>
          <p className="text-body-sm font-medium text-on-surface">
            View Only Mode
          </p>
          <p className="text-body-sm text-on-surface-variant">
            You do not have permission to manage team members. Please contact an
            administrator for access changes.
          </p>
        </div>
      </CardContent>
    </Card>
  );
}

function MemberRow({
  member,
  meUserId,
  roleOptions,
  canManageTeam,
  canUpdateMembers,
  currentUserRoleKey,
  onRoleChange,
  onStatusChange,
  onResend,
}: {
  member: MemberDirectoryOut;
  meUserId?: string;
  roleOptions: RoleOption[];
  canManageTeam: boolean;
  canUpdateMembers: boolean;
  currentUserRoleKey: string;
  onRoleChange: (roleId: string) => void;
  onStatusChange: (status: Exclude<MembershipStatus, "invited">) => void;
  onResend?: () => void;
}) {
  const memberRoleKey = roleKey(member);
  const isSelf = member.user_id === meUserId;
  const canChangeRole =
    canUpdateMembers &&
    memberRoleKey !== "owner" &&
    !isSelf &&
    member.status !== "invited";
  const canChangeStatus =
    canUpdateMembers &&
    !isSelf &&
    memberRoleKey !== "owner" &&
    member.status !== "invited" &&
    (currentUserRoleKey === "owner" ||
      (currentUserRoleKey === "admin" && memberRoleKey === "member"));

  return (
    <TableRow
      className={cn(
        member.status === "invited" && "bg-surface-container-low/70",
      )}
    >
      <TableCell className="min-w-0">
        <MemberIdentity member={member} isSelf={isSelf} />
      </TableCell>
      <TableCell className="min-w-0">
        {canChangeRole ? (
          <Select value={member.role_id} onValueChange={onRoleChange}>
            <SelectTrigger className="h-8 w-full max-w-44 border-0 bg-transparent px-0 shadow-none">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {roleOptions
                .filter((role) => role.key !== "owner")
                .map((role) => (
                  <SelectItem key={role.id} value={role.id}>
                    {role.label}
                  </SelectItem>
                ))}
            </SelectContent>
          </Select>
        ) : (
          <Badge variant="secondary" className="gap-1">
            {roleLabel(roleOptions, member.role_id || memberRoleKey)}
            {memberRoleKey === "owner" ? <Shield className="size-3" /> : null}
          </Badge>
        )}
      </TableCell>
      <TableCell>
        <StatusChip
          meta={statusMeta(MEMBER_STATUS_META, member.status, ACTIVE_STATUS)}
          size="xs"
        />
      </TableCell>
      <TableCell className="min-w-0 text-xs text-on-surface-variant">
        <span className="block truncate">
          {roleDescription(roleOptions, member.role_id || memberRoleKey) || "-"}
        </span>
      </TableCell>
      <TableCell className="text-right">
        {canManageTeam ? (
          <MemberActions
            canChangeRole={canChangeRole}
            canChangeStatus={canChangeStatus}
            isInactive={member.status === INACTIVE_STATUS}
            isInvited={member.status === "invited"}
            roles={roleOptions.filter((role) => role.key !== "owner")}
            currentRoleId={member.role_id}
            onChangeRole={onRoleChange}
            onActivate={() => onStatusChange(ACTIVE_STATUS)}
            onDeactivate={() => onStatusChange(INACTIVE_STATUS)}
            onResend={onResend}
          />
        ) : (
          <Button variant="ghost" size="icon" disabled>
            <MoreVertical />
          </Button>
        )}
      </TableCell>
    </TableRow>
  );
}

function MemberMobileRow({
  member,
  roleOptions,
  canManageTeam,
  canUpdateMembers,
  onRoleChange,
  onStatusChange,
}: {
  member: MemberDirectoryOut;
  roleOptions: RoleOption[];
  canManageTeam: boolean;
  canUpdateMembers: boolean;
  onRoleChange: (roleId: string) => void;
  onStatusChange: (status: Exclude<MembershipStatus, "invited">) => void;
}) {
  return (
    <div className="space-y-3 p-4">
      <div className="flex items-start justify-between gap-3">
        <MemberIdentity member={member} />
        <StatusChip
          meta={statusMeta(MEMBER_STATUS_META, member.status, ACTIVE_STATUS)}
          size="xs"
        />
      </div>
      <div className="flex items-center justify-between gap-3">
        <MetaItem
          label="Role"
          value={roleLabel(roleOptions, member.role_id)}
          tabular={false}
        />
        {canManageTeam ? (
          <div className="flex gap-2">
            <Button
              variant="outline"
              size="sm"
              disabled={!canUpdateMembers}
              onClick={() => {
                const nextRole = roleOptions.find(
                  (role) => role.key !== "owner" && role.id !== member.role_id,
                );
                if (nextRole) onRoleChange(nextRole.id);
              }}
            >
              Role
            </Button>
            {member.status !== "invited" ? (
              <Button
                variant="outline"
                size="sm"
                disabled={!canUpdateMembers}
                onClick={() =>
                  onStatusChange(
                    member.status === INACTIVE_STATUS
                      ? ACTIVE_STATUS
                      : INACTIVE_STATUS,
                  )
                }
              >
                {member.status === INACTIVE_STATUS ? "Activate" : "Deactivate"}
              </Button>
            ) : null}
          </div>
        ) : null}
      </div>
    </div>
  );
}

function MemberIdentity({
  member,
  isSelf,
}: {
  member: MemberDirectoryOut;
  isSelf?: boolean;
}) {
  const name = memberDisplayName(member);
  return (
    <div className="flex min-w-0 items-center gap-2.5">
      <Avatar className="size-7">
        <AvatarFallback className="bg-surface-container-high text-[11px] font-medium text-on-surface">
          {member.status === "invited" ? (
            <Mail className="size-3.5 text-on-surface-variant" />
          ) : (
            initials(member.first_name, member.last_name, member.email)
          )}
        </AvatarFallback>
      </Avatar>
      <div className="min-w-0">
        <p className="truncate text-sm font-medium text-on-surface">
          {member.status === "invited" ? "Pending Invite" : name}
          {isSelf ? " (You)" : ""}
        </p>
        {member.email ? (
          <p className="truncate text-xs text-on-surface-variant">
            {member.email}
          </p>
        ) : null}
      </div>
    </div>
  );
}

function MemberActions({
  canChangeRole,
  canChangeStatus,
  isInactive,
  isInvited,
  roles,
  currentRoleId,
  onChangeRole,
  onActivate,
  onDeactivate,
  onResend,
}: {
  canChangeRole: boolean;
  canChangeStatus: boolean;
  isInactive: boolean;
  isInvited: boolean;
  roles: RoleOption[];
  currentRoleId: string;
  onChangeRole: (roleId: string) => void;
  onActivate: () => void;
  onDeactivate: () => void;
  onResend?: () => void;
}) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" size="icon">
          <MoreVertical />
          <span className="sr-only">Member actions</span>
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-48">
        <DropdownMenuSub>
          <DropdownMenuSubTrigger
            className={
              !canChangeRole ? "pointer-events-none opacity-50" : undefined
            }
          >
            Change Role
          </DropdownMenuSubTrigger>
          <DropdownMenuSubContent className="w-48">
            {roles.map((role) => (
              <DropdownMenuItem
                key={role.id}
                disabled={role.id === currentRoleId}
                onClick={() => onChangeRole(role.id)}
              >
                {role.label}
              </DropdownMenuItem>
            ))}
          </DropdownMenuSubContent>
        </DropdownMenuSub>
        {isInvited ? (
          <DropdownMenuItem disabled={!onResend} onClick={onResend}>
            <RefreshCw className="size-4" />
            Resend Invite
          </DropdownMenuItem>
        ) : (
          <>
            <DropdownMenuSeparator />
            {isInactive ? (
              <DropdownMenuItem
                disabled={!canChangeStatus}
                onClick={onActivate}
              >
                Activate Member
              </DropdownMenuItem>
            ) : (
              <DropdownMenuItem
                disabled={!canChangeStatus}
                variant="destructive"
                onClick={onDeactivate}
              >
                Deactivate Member
              </DropdownMenuItem>
            )}
          </>
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function RoleGuide({ roles }: { roles: RoleOption[] }) {
  return (
    <Card className="rounded-lg border-outline-variant shadow-sm">
      <CardContent className="space-y-3 p-4">
        <div className="flex items-center gap-2 text-label-md uppercase text-on-surface">
          <Info className="size-3.5 text-primary" />
          Role Guide
        </div>
        <div className="space-y-3">
          {roles.map((role, index) => (
            <div key={role.id} className="grid grid-cols-[10px_1fr] gap-2">
              <span
                className={cn(
                  "mt-1.5 size-2 rounded-full",
                  index === 0 && "bg-tertiary",
                  index === 1 && "bg-primary",
                  index > 1 && "bg-outline",
                )}
              />
              <div>
                <p className="text-sm font-medium text-on-surface">
                  {role.label}
                </p>
                <p className="text-xs leading-relaxed text-on-surface-variant">
                  {role.description}
                </p>
              </div>
            </div>
          ))}
        </div>
      </CardContent>
    </Card>
  );
}

function InviteDialog({
  open,
  onOpenChange,
  email,
  onEmailChange,
  roles,
  selectedRoleId,
  onRoleChange,
  selectedRole,
  isPending,
  onSubmit,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  email: string;
  onEmailChange: (email: string) => void;
  roles: RoleOption[];
  selectedRoleId: string;
  onRoleChange: (roleId: string) => void;
  selectedRole?: RoleOption;
  isPending: boolean;
  onSubmit: () => void;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[calc(100vh-2rem)] overflow-hidden p-0 sm:max-w-lg">
        <DialogHeader className="border-b border-outline-variant p-6">
          <DialogTitle className="text-title-lg">Invite Teammate</DialogTitle>
        </DialogHeader>
        <form
          className="grid max-h-[70vh] gap-6 overflow-y-auto p-6"
          onSubmit={(event) => {
            event.preventDefault();
            onSubmit();
          }}
        >
          <div className="grid gap-2">
            <Label htmlFor="invite-email">Email address</Label>
            <div className="relative">
              <Mail className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-on-surface-variant" />
              <Input
                id="invite-email"
                type="email"
                value={email}
                onChange={(event) => onEmailChange(event.target.value)}
                placeholder="name@company.com"
                className="pl-9"
                required
              />
            </div>
          </div>
          <div className="grid gap-2">
            <Label>Role</Label>
            <div className="grid gap-2 sm:grid-cols-2">
              {roles.map((role) => (
                <button
                  key={role.id}
                  type="button"
                  onClick={() => onRoleChange(role.id)}
                  className={cn(
                    "flex w-full gap-3 rounded-lg border border-outline-variant p-3 text-left transition-colors hover:bg-muted",
                    selectedRoleId === role.id &&
                      "border-primary bg-primary/5 ring-1 ring-primary",
                  )}
                >
                  <span
                    className={cn(
                      "mt-1 size-4 rounded-full border border-outline-variant",
                      selectedRoleId === role.id &&
                        "border-primary bg-primary shadow-[inset_0_0_0_4px_var(--card)]",
                    )}
                  />
                  <span>
                    <span className="block text-body-base font-medium">
                      {role.label}
                    </span>
                    <span className="text-body-sm text-on-surface-variant">
                      {role.description}
                    </span>
                  </span>
                </button>
              ))}
            </div>
            {selectedRole ? (
              <p className="text-body-sm text-on-surface-variant">
                Selected access: {selectedRole.description}
              </p>
            ) : null}
          </div>
          <DialogFooter className="sticky bottom-0 -mx-6 -mb-6">
            <Button
              type="button"
              variant="outline"
              onClick={() => onOpenChange(false)}
              disabled={isPending}
            >
              Cancel
            </Button>
            <Button type="submit" disabled={isPending || !selectedRoleId}>
              <Send />
              Send Invitation
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function ManageRolesDialog({
  open,
  onOpenChange,
  roles,
  permissions,
  isLoading,
  canCreateRole,
  onCreateRole,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  roles: RoleOut[];
  permissions: PermissionOut[];
  isLoading: boolean;
  canCreateRole: boolean;
  onCreateRole: () => void;
}) {
  const permissionLabels = new Map(
    permissions
      .filter((permission) => !HIDDEN_PERMISSION_KEYS.has(permission.key))
      .map((permission) => [permission.key, permission.label]),
  );

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[calc(100vh-2rem)] overflow-hidden p-0 sm:max-w-5xl">
        <DialogHeader className="border-b border-outline-variant p-6">
          <div className="flex items-start justify-between gap-4 pr-8">
            <div>
              <DialogTitle className="text-title-lg">Manage Roles</DialogTitle>
              <DialogDescription>
                Review default and custom roles available in this account.
              </DialogDescription>
            </div>
            <Button
              type="button"
              disabled={!canCreateRole}
              onClick={() => {
                onCreateRole();
              }}
            >
              <Plus />
              Create Custom Role
            </Button>
          </div>
        </DialogHeader>
        <div className="max-h-[70vh] space-y-3 overflow-y-auto p-6">
          {isLoading ? (
            <Card className="rounded-lg border-outline-variant">
              <CardContent className="p-5 text-body-sm text-on-surface-variant">
                Loading roles...
              </CardContent>
            </Card>
          ) : null}
          {!isLoading && roles.length === 0 ? (
            <Card className="rounded-lg border-outline-variant">
              <CardContent className="p-5 text-body-sm text-on-surface-variant">
                No roles are available yet.
              </CardContent>
            </Card>
          ) : null}
          {roles.map((role) => {
            const visiblePermissionKeys = role.permission_keys.filter(
              (key) => !HIDDEN_PERMISSION_KEYS.has(key),
            );
            return (
              <Card
                key={role.id}
                className="rounded-lg border-outline-variant shadow-sm"
              >
                <CardContent className="space-y-3 p-4">
                  <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="text-body-base font-semibold text-on-surface">
                          {role.name}
                        </p>
                        <Badge
                          variant={role.is_system ? "secondary" : "outline"}
                        >
                          {role.is_system ? "Default" : "Custom"}
                        </Badge>
                      </div>
                      <p className="mt-1 text-body-sm text-on-surface-variant">
                        {role.description}
                      </p>
                    </div>
                    {!role.is_system ? (
                      <Badge variant="outline" className="shrink-0">
                        {visiblePermissionKeys.length} permissions
                      </Badge>
                    ) : null}
                  </div>
                  {!role.is_system ? (
                    <div className="flex flex-wrap gap-2">
                      {visiblePermissionKeys.slice(0, 10).map((key) => (
                        <Badge
                          key={key}
                          variant="outline"
                          className="max-w-full truncate"
                        >
                          {permissionLabels.get(key) ?? key}
                        </Badge>
                      ))}
                      {visiblePermissionKeys.length > 10 ? (
                        <Badge variant="secondary">
                          +{visiblePermissionKeys.length - 10} more
                        </Badge>
                      ) : null}
                    </div>
                  ) : null}
                </CardContent>
              </Card>
            );
          })}
        </div>
      </DialogContent>
    </Dialog>
  );
}

function CreateRoleDialog({
  open,
  onOpenChange,
  roleName,
  roleDescription,
  onRoleNameChange,
  onRoleDescriptionChange,
  permissionGroups,
  selectedPermissionKeys,
  onTogglePermission,
  isLoading,
  isPending,
  onSubmit,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  roleName: string;
  roleDescription: string;
  onRoleNameChange: (value: string) => void;
  onRoleDescriptionChange: (value: string) => void;
  permissionGroups: Record<string, PermissionOut[]>;
  selectedPermissionKeys: string[];
  onTogglePermission: (key: string) => void;
  isLoading: boolean;
  isPending: boolean;
  onSubmit: () => void;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[calc(100vh-2rem)] overflow-hidden p-0 sm:max-w-3xl">
        <DialogHeader className="flex-row items-start gap-3 border-b border-outline-variant p-6">
          <div className="flex size-10 items-center justify-center rounded-lg bg-primary/10 text-primary">
            <Shield className="size-5" />
          </div>
          <div>
            <DialogTitle className="text-title-lg">
              Create Custom Role
            </DialogTitle>
            <DialogDescription>
              Define specific permissions for a new access tier.
            </DialogDescription>
          </div>
        </DialogHeader>
        <form
          className="grid max-h-[70vh] gap-5 overflow-y-auto p-6"
          onSubmit={(event) => {
            event.preventDefault();
            onSubmit();
          }}
        >
          <div className="grid gap-2">
            <Label htmlFor="role-name">Role Name *</Label>
            <Input
              id="role-name"
              value={roleName}
              onChange={(event) => onRoleNameChange(event.target.value)}
              placeholder="e.g., Support Specialist"
              required
            />
          </div>
          <div className="grid gap-2">
            <Label htmlFor="role-description">Description *</Label>
            <Textarea
              id="role-description"
              value={roleDescription}
              onChange={(event) => onRoleDescriptionChange(event.target.value)}
              placeholder="Briefly describe the purpose of this role..."
              required
            />
          </div>
          <div className="space-y-3">
            <div>
              <p className="text-label-md uppercase text-on-surface">
                Permissions Configuration
              </p>
              <p className="text-body-sm text-on-surface-variant">
                Select the specific actions users with this role can perform.
              </p>
            </div>
            {isLoading ? (
              <Card className="rounded-lg border-outline-variant">
                <CardContent className="p-5 text-body-sm text-on-surface-variant">
                  Loading permissions...
                </CardContent>
              </Card>
            ) : (
              <div className="space-y-4">
                {Object.entries(permissionGroups).map(
                  ([category, permissions]) => (
                    <Card
                      key={category}
                      className="rounded-lg border-outline-variant"
                    >
                      <CardContent className="p-4">
                        <p className="mb-3 text-body-base font-semibold capitalize text-on-surface">
                          {category}
                        </p>
                        <div className="space-y-3 border-t border-outline-variant pt-3">
                          {permissions.map((permission) => (
                            <label
                              key={permission.key}
                              className="flex cursor-pointer items-start gap-3"
                            >
                              <input
                                type="checkbox"
                                checked={selectedPermissionKeys.includes(
                                  permission.key,
                                )}
                                onChange={() =>
                                  onTogglePermission(permission.key)
                                }
                                className="mt-1 size-4 accent-primary"
                              />
                              <span>
                                <span className="block text-body-base font-medium text-on-surface">
                                  {permission.label}
                                </span>
                                <span className="block text-body-sm text-on-surface-variant">
                                  {permission.description}
                                </span>
                              </span>
                            </label>
                          ))}
                        </div>
                      </CardContent>
                    </Card>
                  ),
                )}
              </div>
            )}
          </div>
          <DialogFooter className="sticky bottom-0 -mx-6 -mb-6">
            <Button
              type="button"
              variant="outline"
              onClick={() => onOpenChange(false)}
              disabled={isPending}
            >
              Cancel
            </Button>
            <Button
              type="submit"
              disabled={
                isPending ||
                !roleName.trim() ||
                !roleDescription.trim() ||
                selectedPermissionKeys.length === 0
              }
            >
              Create Role
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function buildRoleOptions(metadata?: AuthMetadataOut): RoleOption[] {
  return buildRoleOptionsFromItems(metadata?.member_roles ?? []);
}

function buildRoleOptionsFromItems(
  items: AuthMetadataOut["member_roles"],
): RoleOption[] {
  return items.map((role) => ({
    id: role.value,
    key: role.key || role.value,
    label: role.label,
    description: role.description ?? "",
  }));
}

function groupPermissions(permissions: PermissionOut[]) {
  return permissions
    .filter((permission) => !HIDDEN_PERMISSION_KEYS.has(permission.key))
    .reduce<Record<string, PermissionOut[]>>((groups, permission) => {
      const category = permission.category;
      groups[category] = groups[category] ?? [];
      groups[category].push(permission);
      return groups;
    }, {});
}

function initials(
  firstName?: string | null,
  lastName?: string | null,
  email?: string | null,
) {
  const value =
    `${firstName?.[0] ?? ""}${lastName?.[0] ?? ""}` ||
    email?.slice(0, 2) ||
    "U";
  return value.toUpperCase();
}

function memberDisplayName(member: MemberDirectoryOut) {
  return (
    [member.first_name, member.last_name].filter(Boolean).join(" ") ||
    member.email ||
    "Member"
  );
}

function roleKey(member: Pick<MemberDirectoryOut, "role_key">) {
  return member.role_key || "member";
}

function roleLabel(roles: RoleOption[], roleIdOrKey?: string | null) {
  const value = roleIdOrKey || "member";
  return (
    roles.find((role) => role.id === value || role.key === value)?.label ??
    value
  );
}

function roleDescription(roles: RoleOption[], roleIdOrKey?: string | null) {
  const value = roleIdOrKey || "member";
  return (
    roles.find((role) => role.id === value || role.key === value)
      ?.description ?? ""
  );
}

function statusLabel(status?: MembershipStatus | null) {
  if (status === INACTIVE_STATUS) return "Inactive";
  if (status === "invited") return "Invited";
  return "Active";
}

function copyInviteLink(invitation: InvitationDeliveryOut) {
  const url = `${window.location.origin}/invitations/accept?token=${invitation.invitation.invitation_token}`;
  void navigator.clipboard.writeText(url);
  toast.success("Invitation link copied");
}
