# Company database analysis

## Snapshot identity

- Source file: `chalcepi_automobile.sql`
- Export: phpMyAdmin / MariaDB `11.4.14`
- Database name: `chalcepi_automobile`
- Original size: 152,268 bytes
- Original SHA-256: `c0a8de6d1a61a7f3fd8539efb22bd113f637786b57e0a19578521006b0a48e50`
- The final checksum remained identical.

## Restored environment

The dump is restored only in the isolated Docker snapshot on loopback port `3309`. The existing PostgreSQL service on `5433` and other MariaDB/MySQL containers remain unchanged. MariaDB runs with `local-infile=0`, log-bin disabled and a dedicated persistent volume.

## Schema summary

- Base tables: 30
- Views: 0
- Triggers: 0
- Stored procedures/functions: 0
- Events: 0
- Storage engine: InnoDB
- Total baseline records: 1,052
- Five `sale_vehicles` rows are the only approved customer-facing vehicle catalog.

The most important relationships are:

- `vehicles.customer_id` -> `customers.id`
- `vehicles.make_model_id` -> `make_models.id`
- `vehicles.vehicle_model_id` -> `vehicle_models.id`
- `quotations.vehicle_id` -> `vehicles.id`
- `invoices.vehicle_id` -> `vehicles.id`
- `invoices.quotation_id` -> `quotations.id`
- `lease_invoices.invoice_id` -> `invoices.id`
- `sale_vehicle_images.vehicle_id` -> `sale_vehicles.id`

## Customer-facing capability classification

1. Available and verified:
   - Vehicle make, model, year, engine capacity, fuel type, transmission, colour, condition and catalog status from `sale_vehicles`.
   - These values are read from the supplied snapshot only.
2. Available but requires clarification:
   - Whether a catalog `status='available'` represents saleability or only a website listing state.
   - Currency and authorization for customer selling prices.
3. Tables with insufficient records:
   - app_config, logistics, inquiries and milestone_reminders are empty. They cannot support customer answers.
4. Not available:
   - Approved service catalogue, opening hours, warranties, booking operations, branch directory and rental operations.
5. Restricted or sensitive:
   - Customer identities, phones, addresses, NIC values, invoice and payment records, purchase costs, internal expenses, investor data, documents and account credentials.

## Data exclusions

The adapter intentionally excludes `customers`, `users`, `vehicles`, `invoices`, `lease_invoices`, `payments`, `invoice_payments`, `quotations`, `expenses`, `cashbook_expenses`, `vehicle_investments` and internal document tables. Product or customer prices must not be inferred from CIF values, invoice amounts, balance fields or purchase costs.

## Snapshot limitations

This is a historical export. It must not be described as current availability or a live selling price. Missing fields must not be interpreted as zero. The snapshot contains no confirmed warranty or service policy.
