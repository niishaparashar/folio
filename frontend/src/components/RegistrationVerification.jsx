import './EmailOtp.css'

export default function RegistrationVerification({
    email, code, setCode, loading, onResend, onChangeEmail, wait,
}) {
    return (
        <div className="folio-otp-section">
            <p role="status">Check your email for a six-digit verification code. It expires in 10 minutes.</p>
            <p>{email}</p>
            <label>
                Verification code
                <input
                    type="text" aria-label="Verification code"
                    inputMode="numeric" autoComplete="one-time-code"
                    pattern="[0-9]{6}" maxLength={6} minLength={6}
                    value={code} onChange={e => setCode(e.target.value.replace(/[^0-9]/g, ''))}
                    required
                />
            </label>
            <div className="folio-otp-actions">
                <button type="button" disabled={loading || wait > 0} onClick={onResend}>
                    {wait > 0 ? 'Resend in ' + wait + 's' : 'Resend verification code'}
                </button>
                <button type="button" disabled={loading} onClick={onChangeEmail}>Change email</button>
            </div>
        </div>
    )
}
