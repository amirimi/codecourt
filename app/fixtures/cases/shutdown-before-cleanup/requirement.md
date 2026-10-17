# Request cancellation and audit

C1. A cancelled request cancels the work it exclusively owns before it finishes cancelling.

C2. Every request leaves exactly one audit entry: `answered` or `request cancelled`.

C3. A cancelled request ends by raising `CancelledError`. It never returns as though it had answered.

C4. A batch that fails stops the rest of its work before it reports the failure.

C5. Shutdown waits for cancelled requests to finish their cleanup before it closes shared resources.
