# Entity-Relationship Diagram

```mermaid
erDiagram
    stores ||--o{ devices : has
    stores ||--o{ staff : employs
    stores ||--o{ items : prices
    stores ||--o{ business_accounts : homes
    stores ||--o{ transactions : records
    stores ||--o{ shift_summaries : closes
    stores ||--o{ eod_summaries : closes
    stores ||--o{ price_change_batches : targets

    transactions ||--o{ transaction_lines : contains
    transactions ||--o{ transaction_taxes : taxes
    transactions ||--o{ tenders : paid_by
    transactions ||--o{ gift_card_events : logs
    transactions ||--o{ cash_drops : records
    transactions ||--o{ business_account_charges : bills

    business_accounts ||--o{ business_account_charges : owes
    price_change_batches ||--o{ price_change_items : includes
    supplier_invoices ||--o{ supplier_invoice_lines : contains
    items ||--o{ supplier_invoice_lines : matched_to
```
