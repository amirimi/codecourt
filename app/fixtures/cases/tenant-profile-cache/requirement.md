# Tenant isolation

T1. A profile loaded for one tenant is only ever returned to that tenant.

T2. Repeated lookups within one tenant may be served from memory.

User ids are allocated per tenant, so the same id names different people in different tenants.
