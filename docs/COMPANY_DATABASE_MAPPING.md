# Company database mapping

## Approved operation: vehicle search

- Repository: `backend.integrations.company_data.catalogue.Catalogue.search`
- Authoritative table: `chalcepi_automobile.sale_vehicles`
- Approved columns: `make`, `model`, `year`, `fuel_type`, `transmission`, `engine_cc`, `color`, `vehicle_condition`, `status`
- Search: bounded full-word matching over make, model and year
- Status rule: only a literal `status='available'` is exposed as the snapshot status
- Result limit: six rows
- Tenant: `local-snapshot` only
- Authorization: dedicated read-only account; no customer or internal identifiers

## Operation mapping

| Voice operation | Source | Current behavior |
|---|---|---|
| Search | `sale_vehicles.make/model/year` | Return a bounded catalog match |
| Specifications | approved specification columns | Return only verified non-null values |
| Availability | `sale_vehicles.status` | State snapshot status and explicitly reject current-availability claims |
| Price | excluded | Return an authorization-safe refusal |
| Private/internal | not sourced | Return a privacy-safe refusal |
| Unknown/unrelated | not sourced | State that the snapshot cannot confirm it |

## Unresolved business rules

The database does not establish whether `sale_vehicles.status` is a live stock flag or only a website visibility setting. It does not establish customer selling-price currency or provide authorization to disclose `sale_vehicles.price`. It does not provide branch, opening-hours, service, warranty or rental policies.

## Retrieval protection

- Pydantic input validation
- Nine preallocated named parameters
- No caller-supplied SQL
- Column allowlist
- Maximum six rows
- Null-safe response validation
- Read timeout and connection timeout
- Fail-closed database-unavailable response
- No synthetic fallback in snapshot mode
