import { useState } from "react";
import { toast } from "sonner";

import { initiateEmailVerification, verifyEmailOtp } from "@/api/emailApi";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

const STEP_EMAIL = "email";
const STEP_CODE = "code";

const errorMessage = (error) =>
  error?.response?.data?.message || "Something went wrong. Please try again.";

/**
 * Two-step email OTP form: enter an address → send a code → enter the code →
 * verify. Shared by the hard wall (VerifyRequired) and the Settings "add
 * email" flow.
 *
 * Renders only the form body; the surrounding chrome (card / dialog, title,
 * escape hatch) and what happens after a successful verify are supplied by the
 * parent via `onVerified`.
 *
 * @component
 * @param {Object} props
 * @param {string} [props.initialEmail] - prefilled address (e.g. the login email).
 * @param {(result: object) => (void|Promise<void>)} props.onVerified - called with
 *   the verify API result after success; the parent decides what happens next.
 * @param {string} [props.idPrefix] - DOM id prefix for the inputs (default "otp").
 */
const OtpVerifyForm = ({ initialEmail = "", onVerified, idPrefix = "otp" }) => {
  const [step, setStep] = useState(STEP_EMAIL);
  const [email, setEmail] = useState(initialEmail);
  const [stateToken, setStateToken] = useState(null);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);

  const sendCode = async () => {
    const target = email.trim();
    if (!target) {
      toast.error("Please enter your email address.");
      return;
    }
    setBusy(true);
    try {
      const { data } = await initiateEmailVerification(target);
      setStateToken(data.state);
      setStep(STEP_CODE);
      toast.success(`Verification code sent to ${target}.`);
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setBusy(false);
    }
  };

  const verify = async () => {
    if (!code.trim()) {
      toast.error("Please enter the 6-digit verification code.");
      return;
    }
    setBusy(true);
    try {
      const { data } = await verifyEmailOtp(stateToken, code.trim());
      await onVerified?.(data);
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setBusy(false);
    }
  };

  const useDifferentEmail = () => {
    setStep(STEP_EMAIL);
    setCode("");
    setStateToken(null);
  };

  // A form, so that Enter in the field does what the step's button does.
  const submitWith = (action) => (e) => {
    e.preventDefault();
    action();
  };

  if (step === STEP_EMAIL) {
    return (
      <form onSubmit={submitWith(sendCode)} noValidate className="space-y-3">
        <Label htmlFor={`${idPrefix}-email`}>Email address</Label>
        <Input
          id={`${idPrefix}-email`}
          type="email"
          value={email}
          disabled={busy}
          onChange={(e) => setEmail(e.target.value)}
          placeholder="name@example.com"
        />
        <Button type="submit" className="w-full" disabled={busy}>
          {busy ? "Sending…" : "Send code"}
        </Button>
      </form>
    );
  }

  return (
    <form onSubmit={submitWith(verify)} noValidate className="space-y-3">
      <Label htmlFor={`${idPrefix}-code`}>
        Enter the 6-digit code sent to {email}
      </Label>
      <Input
        id={`${idPrefix}-code`}
        inputMode="numeric"
        autoComplete="one-time-code"
        value={code}
        disabled={busy}
        onChange={(e) => setCode(e.target.value)}
        placeholder="123456"
      />
      <p className="text-xs text-muted-foreground">
        Didn&apos;t get the code? Check your spam folder or resend it.
      </p>
      <Button type="submit" className="w-full" disabled={busy}>
        {busy ? "Verifying…" : "Verify"}
      </Button>
      <div className="flex justify-between text-sm">
        <Button
          type="button"
          variant="link"
          className="h-auto p-0 text-muted-foreground"
          onClick={sendCode}
          disabled={busy}
        >
          Resend code
        </Button>
        <Button
          type="button"
          variant="link"
          className="h-auto p-0 text-muted-foreground"
          onClick={useDifferentEmail}
          disabled={busy}
        >
          Change email
        </Button>
      </div>
    </form>
  );
};

export default OtpVerifyForm;
