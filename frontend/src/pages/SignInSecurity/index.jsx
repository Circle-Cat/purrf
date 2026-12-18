import { useState } from "react";
import { toast } from "sonner";

import {
  Card,
  CardHeader,
  CardTitle,
  CardDescription,
  CardAction,
  CardContent,
} from "@/components/ui/card";
import { Button } from "@/components/ui/button";

import {
  initiateSetPrimary,
  confirmSetPrimary,
  initiateUnlink,
  confirmUnlink,
  removeContactEmail,
} from "@/api/emailApi";
import { useEmailSettings } from "@/pages/SignInSecurity/hooks/useEmailSettings";
import { identityLabel } from "@/pages/SignInSecurity/providers";
import SignInMethodList from "@/pages/SignInSecurity/components/SignInMethodList";
import AddEmailDialog from "@/pages/SignInSecurity/components/AddEmailDialog";
import StepUpConfirmDialog from "@/pages/SignInSecurity/components/StepUpConfirmDialog";

const errorMessage = (error, fallback) =>
  error?.response?.data?.message || fallback;

/**
 * Sign in & security settings page.
 *
 * A single card backed by `GET /auth/emails`, listing the account's sign-in
 * methods and its contact emails together: set a method's email as the
 * primary contact (step-up OTP), remove a method (step-up OTP; its email
 * address stays on the account as a contact-only row and can still be used
 * to sign in), add a backup email with immediate verification (email OTP in
 * the dialog), and remove a non-primary contact email (the server refuses to
 * remove the address behind the caller's own current passwordless session).
 *
 * @component
 */
const SignInSecurity = () => {
  const {
    isLoading,
    loadFailed,
    emails,
    internalIdentities,
    externalIdentities,
    refresh,
  } = useEmailSettings();
  const [addOpen, setAddOpen] = useState(false);
  const [primaryTarget, setPrimaryTarget] = useState(null);
  const [unlinkTarget, setUnlinkTarget] = useState(null);

  // Step-up codes go to the current primary; name the actual address in the
  // dialogs so the user knows which inbox to check.
  const primaryEmail =
    emails.find((email) => email.isPrimary)?.email ??
    "your primary contact email";

  const handleSetPrimary = async (email) => {
    try {
      const { data } = await initiateSetPrimary(email.emailId);
      setPrimaryTarget({
        emailId: email.emailId,
        email: email.email,
        state: data.state,
      });
    } catch (error) {
      toast.error(
        errorMessage(
          error,
          "Could not start setting your primary contact email.",
        ),
      );
    }
  };

  const handleConfirmSetPrimary = async (code) => {
    try {
      await confirmSetPrimary(primaryTarget.emailId, primaryTarget.state, code);
      setPrimaryTarget(null);
      toast.success("Primary contact email updated.");
      await refresh();
    } catch (error) {
      toast.error(
        errorMessage(error, "Could not set your primary contact email."),
      );
    }
  };

  const handleResendSetPrimary = async () => {
    const { emailId } = primaryTarget;
    const { data } = await initiateSetPrimary(emailId);
    // The dialog may have closed while the new code was on its way; setting
    // a state then would open it again with no email in it.
    setPrimaryTarget((t) =>
      t?.emailId === emailId ? { ...t, state: data.state } : t,
    );
  };

  const handleUnlink = async (identity) => {
    try {
      const { data } = await initiateUnlink(identity.identityId);
      setUnlinkTarget({
        identityId: identity.identityId,
        label: identityLabel(identity),
        state: data.state,
      });
    } catch (error) {
      toast.error(
        errorMessage(error, "Could not start removing this sign-in method."),
      );
    }
  };

  const handleConfirmUnlink = async (code) => {
    try {
      await confirmUnlink(unlinkTarget.identityId, unlinkTarget.state, code);
      setUnlinkTarget(null);
      toast.success("Sign-in method removed.");
      await refresh();
    } catch (error) {
      toast.error(errorMessage(error, "Could not remove this sign-in method."));
    }
  };

  const handleResendUnlink = async () => {
    const { identityId } = unlinkTarget;
    const { data } = await initiateUnlink(identityId);
    // As for the primary email: a closed dialog stays closed.
    setUnlinkTarget((t) =>
      t?.identityId === identityId ? { ...t, state: data.state } : t,
    );
  };

  const handleRemoveEmail = async (emailRow) => {
    try {
      await removeContactEmail(emailRow.emailId);
      toast.success("Email removed.");
      await refresh();
    } catch (error) {
      toast.error(errorMessage(error, "Could not remove this email."));
    }
  };

  return (
    <div className="flex flex-col gap-4 py-8">
      <Card>
        <CardHeader>
          <CardTitle>Emails &amp; sign-in methods</CardTitle>
          <CardDescription>
            Manage the email addresses and sign-in methods linked to your Purrf
            account. Account notifications will be sent to your primary contact
            email.
          </CardDescription>
          <CardAction>
            <Button
              size="sm"
              variant="outline"
              onClick={() => setAddOpen(true)}
              data-whats-new="add-email"
            >
              Add email
            </Button>
          </CardAction>
        </CardHeader>
        <CardContent>
          {!isLoading && loadFailed ? (
            <div className="flex flex-col items-start gap-3">
              <p className="m-0 text-sm text-muted-foreground">
                Couldn't load your sign-in methods.
              </p>
              <Button onClick={refresh}>Retry</Button>
            </div>
          ) : (
            <SignInMethodList
              emails={emails}
              internalIdentities={internalIdentities}
              externalIdentities={externalIdentities}
              isLoading={isLoading}
              onUnlink={handleUnlink}
              onSetPrimary={handleSetPrimary}
              onRemove={handleRemoveEmail}
            />
          )}
        </CardContent>
      </Card>

      <AddEmailDialog
        open={addOpen}
        onOpenChange={setAddOpen}
        onAdded={refresh}
      />

      <StepUpConfirmDialog
        open={primaryTarget !== null}
        onOpenChange={(o) => {
          if (!o) setPrimaryTarget(null);
        }}
        title="Change primary contact email"
        description={`To make ${primaryTarget?.email} your primary contact email, enter the 6-digit code we sent to ${primaryEmail}.`}
        confirmLabel="Make primary contact"
        otpEmail={primaryEmail}
        onConfirm={handleConfirmSetPrimary}
        onResend={handleResendSetPrimary}
      />

      <StepUpConfirmDialog
        open={unlinkTarget !== null}
        onOpenChange={(o) => {
          if (!o) setUnlinkTarget(null);
        }}
        title="Remove sign-in method"
        description={`To remove ${unlinkTarget?.label}, enter the 6-digit code sent to ${primaryEmail}. This removes only that sign-in method — the address stays on your account and can still be used with Email OTP. To fully disconnect it, remove its Email OTP as well.`}
        confirmLabel="Remove sign-in method"
        confirmVariant="destructive"
        otpEmail={primaryEmail}
        onConfirm={handleConfirmUnlink}
        onResend={handleResendUnlink}
      />
    </div>
  );
};

export default SignInSecurity;
