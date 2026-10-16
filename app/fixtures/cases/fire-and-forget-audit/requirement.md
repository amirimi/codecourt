# Request cancellation and audit

C1. A cancelled request cancels the work it exclusively owns before it finishes cancelling.

C2. Every request leaves exactly one audit entry: `answered` or `request cancelled`.
