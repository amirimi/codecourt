# Request cancellation

C1. A cancelled request cancels the work it exclusively owns before it finishes cancelling.

A request exclusively owns a worker when the request created it and no other component holds a reference to it.
