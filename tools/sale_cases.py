"""Sale Management test cases for the Excel report.

The cases themselves live in docs/SALE_MANAGEMENT.md (section 5 tables); this module parses them into catalog `TC`
rows so the doc stays the single source. Only cases executed on staging carry an `Actual Result` (ACTUAL below).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

DOC = Path(__file__).resolve().parent.parent / "docs" / "SALE_MANAGEMENT.md"
BUGS = Path(__file__).resolve().parent.parent / "test_data" / "bug_logs.json"

PRECOND = ("Logged in as pms_tc11@gmail.com (Owner); Manik Pharma B-1 (or B-2 for the parallel run) selected and verified in the sidebar "
           "- re-test from 2026-11-19; earlier runs used Manik Pharma")
PRIORITY = {"P1": "High", "P2": "Medium", "P3": "Low"}
DATA = "Customer Manik Hossain (+8801521503629, loyalty member) where a customer is needed"

# section code -> (Module, Feature)
SECTIONS = {
    "SC": ("Sale", "Sale Config"),
    "LC": ("Sale", "Loyalty Config"),
    "CU": ("Sale", "Customer List"),
    "PC": ("Sale", "POS - product search and cart"),
    "HS": ("Sale", "POS - Hold sale"),
    "CK": ("Sale", "POS - Checkout, payment and settlement"),
    "IV": ("Sale", "Inventory deduction, COGS and profit"),
    "LY": ("Sale", "Loyalty at POS"),
    "CA": ("Sale", "Cashier approval workflow"),
    "SR": ("Sale", "Sale Record and post-sale operations"),
    "RT": ("Sale", "Sale Return"),
    "DB": ("Cross-module", "Dashboard reconciliation"),
    "NF": ("Platform", "Sale - security and non-functional"),
    "CALC": ("Sale", "Sale calculation against the workbook"),
    "DC": ("Sale", "Due collection"),
    "RN": ("Sale", "Sale Return (new process)"),
}

# id -> (actual result, bug id, evidence, remarks) for cases executed on staging 2026-10-27
ACTUAL = {
    "TC-SALE-SC-01": ("Seven toggles + Business Type shown; all OFF, Retail; matches GET sales-configs/598.", "", "", ""),
    "TC-SALE-SC-10": ("Search 'napa' lists 5 options, all '0 pcs 0 box', with Out of Stock Sale OFF.", "BUG-SALE-001", ".playwright-mcp/sale-search-oos-off.png", ""),
    "TC-SALE-SC-17": ("'0 pcs / 0 box' shown in the dropdown and the cart Stock column with Stock Qty OFF.", "BUG-SALE-002", ".playwright-mcp/sale-cart-oos.png", ""),
    "TC-SALE-SC-19": ("'BEXIMCO PHARMACEUTICALS LTD.' shown in the dropdown and the product detail line with Company Name OFF.", "BUG-SALE-003", ".playwright-mcp/sale-selected.png", ""),
    "TC-SALE-SC-21": ("Checkout shows no profit/margin with Profit Margin OFF.", "", ".playwright-mcp/sale-checkout.png", ""),
    "TC-SALE-SC-23": ("No rack number shown with Rack Number OFF (ON state not exercised).", "", "", ""),
    "TC-SALE-LC-01": ("Four numeric fields (Earning Tk/pt, Redemption pts/Tk, Min redeem, Max redeem); all 0.", "", "", ""),
    "TC-SALE-CU-01": ("Empty pharmacy: tiles 0, 'No customers found'.", "", "", ""),
    "TC-SALE-CU-02": ("Drawer shows Name*, Phone*(+880), Address, Balance Advance/Due, Discount %, Due Payment Date, Status Active, Loyalty Member Inactive, Note.", "", ".playwright-mcp/customer-add.png", ""),
    "TC-SALE-CU-12": ("Cancel closed the empty drawer; nothing saved.", "", "", "Filled-form cancel not tested."),
    "TC-SALE-CU-20": ("Ledger lists 7 records (#INV-31, #INV-32, #PAY-CUS-33..37) and opening balance Tk 100 Cr for a customer with 0 orders and Tk 0 balance; no ledger API call.", "BUG-SALE-007", ".playwright-mcp/cust-ledger.png", ""),
    "TC-SALE-CU-21": ("Payment History: balance Tk 0, 0 payments, 'No payments recorded yet', 'Add New Payment' button.", "", "", "Tender grouping not tested (no payments)."),
    "TC-SALE-CU-26": ("Drawer shows 'Nusrat Jahan', 01912-345680, Advance Tk 2,600, 10% discount, 11 points, 3 orders / Tk 21,400 and 3 recent invoices; no API call; list/API say Manik Hossain, 0 pts, 0 orders.", "BUG-SALE-006", ".playwright-mcp/cust-details.png", ""),
    "TC-SALE-CU-27": ("Menu: View Details, Customer Ledger, Payment History, Edit. Add Payment is inside Payment History; its Payment Type offers Payment / Return / Bad Debts.", "", "", ""),
    "TC-SALE-CU-28": ("GET customers/598: Manik Hossain, +8801521503629, loyaltyPoint 0, totalOrders 0, balance 0, active - equals the list row.", "", "", ""),
    "TC-SALE-PC-01": ("'Cart is empty', Retail selected, Hold List 0, Hold/Checkout disabled, Total Tk 0.00.", "", "", ""),
    "TC-SALE-PC-02": ("'napa' returns 5 NAPA variants with strength, form, generic and company.", "", ".playwright-mcp/sale-search-oos-off.png", ""),
    "TC-SALE-PC-05": ("Selecting NAPA 500 MG fills price 1.20/pc and shows Last Purchase Tk 1.06, Qty/Box 510.", "", ".playwright-mcp/sale-selected.png", ""),
    "TC-SALE-PC-06": ("5 pcs added: row 5 pc, Sale/pc 1.20, Sale/bx 612.00, price Tk 6.00, Cart Items 1, total Tk 6.00.", "", ".playwright-mcp/sale-cart-oos.png", "Product had 0 stock (see BUG-SALE-001)."),
    "TC-SALE-PC-16": ("Trash icon removes the line immediately; cart empty; no confirmation.", "", "", "No confirmation (OBS-SALE-007)."),
    "TC-SALE-PC-18": ("Cart still held 1 item after a full reload of /sale.", "", "", "Clearing after Complete Sale not tested."),
    "TC-SALE-HS-09": ("Hold Current Sale is disabled while the cart is empty.", "", "", ""),
    "TC-SALE-CK-01": ("Checkout shows items, Total Price, Discount, Round Off, Final Price, Total Paid, Due; paid pre-filled = final.", "", ".playwright-mcp/sale-checkout.png", ""),
    "TC-SALE-CK-03": ("10 % on Tk 120 -> Discount Amount Tk 12.00, Final Price Tk 108.00.", "", "", "Sale not completed."),
    "TC-SALE-CK-05": ("150 and -5 stay in the box; discount amount remains Tk 0.00; no message.", "", "", "OBS-SALE-008: no feedback. 0, = total, text not tested."),
    "TC-SALE-CK-11": ("Customer Manik Hossain, final 120, paid 100 -> New Balance (Due) Tk 20.00, Due Tk 20.00.", "", "", "Preview only; Complete Sale not clicked."),
    "TC-SALE-CK-12": ("Paid 150 -> New Balance (Adv.) Tk 30.00, Due Tk 0.00.", "", ".playwright-mcp/checkout-paid150.png", "Preview only; Complete Sale not clicked."),
    "TC-SALE-CK-21": ("Search 'Manik' returns 'Manik Hossain (+8801521503629)'; panel shows Previous Balance (Adv.) Tk 0.00, New Balance, Loyalty Points 0 and 'Apply Max Loyalty Points'.", "", ".playwright-mcp/checkout-customer.png", "OBS-SALE-009."),
    "TC-SALE-CA-09": ("/cashier opens with 'Queue is Empty' while Separate Cashier is OFF.", "", "", "OBS-SALE-006: requirement gap."),
    "TC-SALE-SR-01": ("Tiles Total Sales (0)/Collected/Profit/Due Tk 0; grid columns as listed; filters Search, Date Range, Status, Payment Method, Channel, Sold By, Reset.", "", ".playwright-mcp/sale-record.png", ""),
    "TC-SALE-RT-01": ("/sale-return shows 'No sale selected', search box and 'Go to Return Checkout'.", "", "", "Return Sale entry from Sale Record not tested (no sales)."),
    "TC-SALE-DB-01": ("Dashboard loaded with all widgets.", "", "", ""),
    "TC-SALE-DB-02": ("Sale Summary: Sales Tk 0, Profit Tk 0 (Today); Sale Record: 0 sales (no date filter).", "BUG-SALE-004", "", "To confirm: Staff Performance period."),
    "TC-SALE-DB-03": ("Staff Performance: Owner 3 / Tk 3,371, Nusrat Jahan 2 / Tk 796, Karim Ahmed 2 / Tk 656 while Sale Record has 0 sales.", "BUG-SALE-004", "", "To confirm."),
    "TC-SALE-DB-08": ("Expiring Stock rows read '1 Jan 1970 - expired 20753d ago'.", "BUG-SALE-005", "", ""),
    "TC-SALE-NF-01": ("Fresh session: /sale redirected to /login; direct API call without the app token returned 401.", "", "", "Other routes not tried."),
}


# second execution round (2026-10-27): real test sales on TEST PRODUCT 1200 (cost 7.32/pc, sale 50/pc), customer Manik Hossain
ACTUAL.update({
    "TC-SALE-SC-11": ("Cart accepted Qty 99,99,99,999 pcs for TEST PRODUCT (stock 1,08,413) with Out of Stock Sale OFF; checkout not exercised.", "BUG-SALE-001", "", "Checkout-time stock check not verified."),
    "TC-SALE-SC-13": ("Price 6.00 passed the cart; Complete Sale was blocked with 'Selling TEST PRODUCT below cost is not allowed for this pharmacy.' (FEFO cost 7.32/pc); no sale created.", "", "", "OBS-SALE-010: message does not state the cost."),
    "TC-SALE-SC-24": ("With Separate Cashier OFF, Complete Sale finalised at once: Sale Record row, stock, Treasury and Dashboard updated.", "", "", ""),
    "TC-SALE-PC-04": ("No crash for NAPA/napa/padded, 1 char, ', <b>, 200 chars, Bangla (0 results for ' and Bangla). '%' returns unrelated products (wildcard).", "", "", "Parallel worker A."),
    "TC-SALE-PC-07": ("Blank or text Qty -> 'Qty is required'; nothing added.", "", "", ""),
    "TC-SALE-PC-08": ("Qty 0 and -1: nothing added, no message; 0.5 -> 1 pc and 2.5 -> 3 pc silently; 99,99,99,999 accepted.", "BUG-SALE-016", "", ""),
    "TC-SALE-PC-09": ("Sale/bx = Tk 500.00 for Sale/pc Tk 50.00 with 10 pcs/box; Box line added as '1 box'.", "", "", "Stock deduction by box not run."),
    "TC-SALE-PC-10": ("0, -1, 0.001, 1.234 -> 'Sale price can't be less than purchase price'; 50.5 accepted (Sale/bx 505.00); 10,00,00,000 accepted.", "", "", "No upper limit (BUG-SALE-016)."),
    "TC-SALE-PC-11": ("3 pc x Tk 50 with 10 % -> Disc 10 %, line Tk 135.00 (was 150.00), total Tk 135.00.", "", "", ""),
    "TC-SALE-PC-12": ("Tk 50 and Tk 100 line discounts on 2 pc x 50 were accepted and added.", "", "", "Resulting totals not read."),
    "TC-SALE-PC-13": ("101 % and Tk 101 on a Tk 100 line -> 'Discount must not be greater than total price'; 100 % and Tk 100 accepted; -1 % accepted (shown as '-').", "BUG-SALE-016", "", ""),
    "TC-SALE-PC-20": ("Wholesale shows Last Purchase/box Tk 33.20, Sale Price/box Tk 50.00, Qty Box; the click also saved businessType WHOLESALE for every session (PUT sales-configs/update/598); restored to RETAIL.", "BUG-SALE-014", "", ""),
    "TC-SALE-HS-01": ("Hold Current Sale held the cart immediately; no note field was offered.", "", ".playwright-mcp/hold-list.png", "SRS: optional reference note."),
    "TC-SALE-HS-02": ("Hold without note: cart cleared, Hold List badge 1; list shows Hold Id 1, Walk in Customer, 27 Oct 2026 01:21 pm, 1 items, Tk 135.", "", ".playwright-mcp/hold-list.png", ""),
    "TC-SALE-HS-05": ("2 pcs of 3BIOTIC 100GM held, stock then sold to 0, hold resumed (line back, entry removed), Complete Sale refused: 400 'Not enough stock of 3BIOTIC 100GM: available 0, requested 2'.", "", "", "Manual finish 2026-11-01; automated test test_held_cart_does_not_reserve_stock not yet green end to end."),
    "TC-SALE-HS-03": ("Resume restored 3 pc, Tk 50, 10 %, Tk 135.00; entry removed; Hold List badge 0 and disabled.", "", "", ""),
    "TC-SALE-CK-02": ("#SALE_20261027_01: Tk 100 paid CASH, status Paid, profit 85.36; stock -2; Treasury cash +100; Dashboard Sales Tk 100.", "", ".playwright-mcp/sale1-details.png", ""),
    "TC-SALE-CK-09": ("Dialog 'Payment Shortfall - Settlement Choice' > Less & Sale / Discount: #SALE_20261027_02 bill Tk 80 (-Tk 20 disc), Paid, profit 65.36 (85.36 - 20); Treasury +80.", "", ".playwright-mcp/underpay-after.png", ""),
    "TC-SALE-CK-10": ("Dialog 'Excess Payment' says return Tk 30 change; saved sale #SALE_20261027_03 shows Paid Tk 130, Due 0, status Advance, profit 85.36; Treasury +130; Dashboard profit +30.", "BUG-SALE-008", ".playwright-mcp/overpay-state.png; .playwright-mcp/sale3-details.png", ""),
    "TC-SALE-CK-11": ("Manik Hossain, paid 60 of 100, 'Due & Sale': #SALE_20261027_04 Paid 60, Due 40; customer Due Tk 40, orders 1, spent Tk 100; Sale Record Due tile Tk 40.", "", ".playwright-mcp/sale4-state.png", ""),
    "TC-SALE-CK-20": ("Walk-in overpay sale was saved with status 'Advance' although a walk-in cannot hold a balance.", "BUG-SALE-008", ".playwright-mcp/sale3-details.png", ""),
    "TC-SALE-IV-01": ("Stock 1,08,418 -> 1,08,411 after 4 sales (8 pcs) and a 1-pc return; -> 1,08,413 after cancelling #01.", "", "", ""),
    "TC-SALE-IV-05": ("Sale Details: 2 pc, Cost Tk 14.64 (Tk 7.32/pc), Profit Tk 85.36 = 100 - 14.64.", "", ".playwright-mcp/sale1-details.png", ""),
    "TC-SALE-IV-09": ("Less & Sale deficit of Tk 20 cut profit from 85.36 to 65.36 on the single line.", "", "", "Multi-line allocation not run."),
    "TC-SALE-IV-13": ("After the sales: Sale Record profit 321 vs Dashboard 351; Sale Record tiles still include the cancelled sale while Dashboard excludes it.", "BUG-SALE-008", "", "See BUG-SALE-010."),
    "TC-SALE-SR-02": ("After cancelling #01 the tiles stay Total Sales (5) Tk 410 / Collected Tk 385 / Profit Tk 289 (cancelled sale and return counted).", "BUG-SALE-010", "", ""),
    "TC-SALE-SR-06": ("Sale Details lists Channel, Customer, Pricing Breakdown, items with Cost and Profit; no batch / expiry breakdown.", "BUG-SALE-015", ".playwright-mcp/sale1-details.png", ""),
    "TC-SALE-SR-09": ("Pay Due drawer (Payment / Return / Bad Debts, amount, method CASH/BANK/CARD/MFS, note): Tk 15 on Due 40 -> sale Paid 75 / Due 25, customer Due 25, Cash +15; amounts 0, -5 rejected ('must be greater than 0'); 100 previews Advance Tk 60.", "", ".playwright-mcp/paydue-15.png", "Voucher print not run; 40.5 previews 'Advance Tk 1' (rounding)."),
    "TC-SALE-SR-10": ("Cancel Sale #01: status Cancelled; stock +2 (1,08,413); Cash -100 ('out Tk 100'); Dashboard Sales 380 -> 280.", "", "", "Tiles: BUG-SALE-010."),
    "TC-SALE-SR-12": ("Dialog 'Cancel this sale? ... Keep it / Yes, cancel it'; Keep it left the sale Paid; Yes cancelled it.", "", ".playwright-mcp/cancel-dialog.png", "No reason field; double-click not run."),
    "TC-SALE-RT-03": ("Sale #02 (Tk 100, Less Tk 20): returning 1 of 2 pcs shows Return to Customer Tk 40.00 (Total was Tk 80, Revised Tk 40).", "", ".playwright-mcp/return-checkout2.png", ""),
    "TC-SALE-RT-05": ("Partial return of 1 of 2 pcs completed ('Sale return has been submitted successfully').", "", "", "Over-return not run (worker C failed)."),
    "TC-SALE-RT-09": ("Net realised price used the Tk 20 less-deficit (40 not 50).", "", "", ""),
    "TC-SALE-RT-10": ("Product stock rose 1,08,410 -> 1,08,411 after the return. FEFO test: after returning a whole sale the pieces went back to the earlier-expiry batch they came from.", "", "", "Automated: tests/sale/stock/test_fefo_batches.py::test_return_restores_the_source_batch (PASSED 2026-10-29)."),
    "TC-SALE-RT-11": ("Dashboard Sale Summary: Customer Return Tk 40, Profit 351 -> 319; Sale Record Profit 321 -> 289 (-32).", "", "", ""),
    "TC-SALE-RT-12": ("Cash refund of Tk 40: Cash stayed Tk 3,29,740, 'out Tk 0', Total Treasury 33,23,620, Cash Closer expected Tk 385.", "BUG-SALE-009", "", ""),
    "TC-SALE-RT-13": ("Walk-in return refund did not reduce Treasury cash (see RT-12).", "BUG-SALE-009", "", ""),
    "TC-SALE-RT-15": ("Return Record lists '#SALE_20261027_05', Return Amount Tk 40.00, Active; tile 'Total Sales (1) / Tk 0'; Sale Record tile became Total Sales (5).", "BUG-SALE-011", "", ""),
    "TC-SALE-DB-04": ("Customer Due Tk 25 on Dashboard = Customer List Due 25 = Sale Record Due 25; Due Collect Total due matched (40 earlier).", "", "", "BUG-SALE-012: due not listed in tabs."),
    "TC-SALE-DB-05": ("Sale +100/+80/+130/+60 and collection +15 hit Cash exactly; cancel -100 reversed; the Tk 40 return refund did not.", "BUG-SALE-009", "", ""),
    "TC-SALE-DB-07": ("Product Movers: TEST PRODUCT 6 pcs, Tk 280, 100 % after sales 1-3.", "", "", ""),
    "TC-SALE-CU-14": ("Name, case, partial name/phone, '+880152', padded and unmatched ('zzz' -> No customers found) all correct; '%' freezes the list (URIError).", "BUG-SALE-013", ".playwright-mcp/customer-percent.png", ""),
    "TC-SALE-CU-18": ("Collected Tk 15 of Due 40 -> Due 25 (customer, sale, Dashboard Customer Due); Cash +15.", "", ".playwright-mcp/paydue-15.png", "Over-payment previewed as Advance."),
    "TC-SALE-CU-24": ("After one sale: Total Orders 1, Total Spent Tk 100, Balance Due Tk 25 (after Tk 15 paid).", "", "", ""),
})


def _type(scn: str, steps: str) -> str:
    t = (scn + " " + steps).lower()
    if "boundar" in t:
        return "Boundary"
    if any(w in t for w in ("invalid", "reject", "block", "denied", "unauth", "empty submit", "required", "duplicate", "over-", "cannot", "wrong")):
        return "Negative"
    return "Positive"


ACTUAL.update({
    "TC-SALE-CU-03": ("Name 'QA Test' + phone 1712345678 created: listed as +8801712345678, balance Tk 0, orders 0, loyalty '-', Active.", "", "Customer List 2026-10-27 (screenshot not kept)", "Created by the parallel worker; two QA Test customers now exist."),
    "TC-SALE-CU-05": ("Empty: 'Customer full name is required' + 'Phone number is required'; name only -> phone message; phone only -> name message; drawer stays open.", "", "", ""),
    "TC-SALE-CU-06": ("3 digits -> 'Enter a valid phone number, e.g. 1712345678'; 8 digits -> same message; letters are stripped by the field (empty -> required).", "", "", "14 digits / 0000000000 not verified."),
    "TC-SALE-CU-09": ("Discount 101 saved as 100 (Edit shows 100) with no message.", "", "", "OBS-SALE-016; -1 / text not run."),
    "TC-SALE-CU-15": ("Status options Active/Inactive; Channel Online store/Counter only; tabs Advance 1 and Loyalty 1 list the customer; Reset Filters restores the list.", "", "", "Due tab click timed out in the worker."),
    "TC-SALE-CK-12": ("Manik Hossain (Due 25) paid 80 on a 50 bill -> Excess dialog 'Advance & Sale'; sale #SALE_20261027_06 Advance, Cash +80; customer Advance Tk 5 (25 due offset by 30).", "", "Checkout dialog observed 2026-10-27 (screenshot not kept)", "Settlement correct; preview wrong: BUG-SALE-017."),
    "TC-SALE-CK-13": ("Customer with Due Tk 25 shown as 'Previous Balance (Adv.) Tk 25.00'; New Balance (Adv.) Tk 55.00; dialog 'Current Due: Tk 0.00'.", "BUG-SALE-017", "Checkout dialog observed 2026-10-27 (screenshot not kept)", ""),
    "TC-SALE-CK-16": ("Walk-in, Tk 30 CASH + Tk 20 CARD (+ button adds a row; Due auto-updates to 0): sale #SALE_20261027_07 Paid, payments 'CASH | CARD', profit Tk 42.68.", "", "split-payment checkout (screenshot not kept)", "Per-tender treasury split not checked."),
    "TC-SALE-SR-03": ("Search 20261027_04, Manik, 8801521503629 and 'Manik' with spaces find #04; full id SALE_20261027_02, 20261027_02 and 'walk' return no rows; '_02' returns #06 and #04.", "BUG-SALE-018", "", ""),
    "TC-SALE-SR-04": ("Status options Paid/Due/Cancelled/Returned (Cancelled -> 1 row); Payment CASH 3 rows / CARD 1 row; Channel Counter (POS)/Online Store; Sold By empty.", "", "", "OBS-SALE-013; date range not run."),
    "TC-SALE-SR-05": ("2026-11-01, 82 sales in range: page sizes 10/20/50/100; 'Showing 81-82 of 82' on page 9; pages 1 and 2 at 10 per page equal page 1 at 20; no overlap between pages. Headers have no sorters (the SRS does not ask for sorting).", "", "", "OBS-SALE-014."),
    "TC-SALE-SR-07": ("Row Actions > Edit Sale opens /sale/edit/62 with the sale lines, Retail/Wholesale, search and cart.", "", "", "Saving an edit and Edit History not run."),
    "TC-SALE-RT-06": ("Return Qty 3 on a 2-pc sale: box keeps 3, refund capped at Tk 100, no message.", "BUG-SALE-020", "", "Complete Return not attempted. Automated 2026-10-29: a second return above what is left is refused (Go to Return Checkout is disabled) - tests/sale/returns/test_sale_return.py::test_return_beyond_remaining_is_refused PASSED."),
    "TC-SALE-RT-07": ("0 and -1 accepted (refund Tk 0), 0.5 -> Tk 25, 'abc' kept in the box; no inline error.", "BUG-SALE-020", "", ""),
    "TC-SALE-RT-14": ("Return Sale on Cancelled #SALE_20261027_01 opens /sale-return?saleId=59 with the lines, no block or message.", "BUG-SALE-019", "", "Complete Return not attempted."),
})

ACTUAL.update({
    "TC-SALE-SC-02": ("PUT sales-configs/update/598 sent all fields; after Save the toggles stay (reload) for outOfStockSale, allowLossSale, stockQty, companyName, profitMargin, rackNo and separateCashier; each restored to OFF afterwards.", "", "", "Toggles were saved together, not one at a time."),
    "TC-SALE-SC-06": ("After saving, /sale in the same session applied the changes (Rack No column, Approximate Profit line) without re-login.", "", "", ""),
    "TC-SALE-SC-12": ("Out of Stock Sale ON: 2 pcs of NAPA 500 MG (0 stock) sold, #SALE_20261027_08 Paid Tk 2 (round-off -0.40); product stock then shows -2 pcs / -0 box.", "", "", "Cost and profit 'Pending' (OBS-SALE-017)."),
    "TC-SALE-SC-15": ("Allow Loss Sale ON: TEST PRODUCT 2 pcs at Tk 6 (cost 7.32) completed as #SALE_20261027_09, profit Tk -2.64.", "", "", "Audit entry for the loss sale not checked."),
    "TC-SALE-SC-18": ("Stock shown as '0 pcs / 0 box' in the dropdown and a Stock column in the cart.", "", "", "Same display when OFF: BUG-SALE-002."),
    "TC-SALE-SC-20": ("Company 'BEXIMCO PHARMACEUTICALS LTD.' shown in the dropdown and cart.", "", "", "Same display when OFF: BUG-SALE-003."),
    "TC-SALE-SC-22": ("Profit Margin ON: checkout showed 'Approximate Profit Tk -2.64' for 12 - 14.64; the line disappears when OFF.", "", "", ""),
    "TC-SALE-SC-23": ("Rack Number ON: a 'Rack No' column appears in the cart (value '-' for the product).", "", "", "Rack value display not verified (product has no rack)."),
    "TC-SALE-SC-25": ("Separate Cashier ON: Complete Sale toasted 'Sale Complete'; the sale appeared in /cashier (Waiting in Queue 1) and in Sale Record as Paid with profit and counted in Total Collected.", "BUG-SALE-021", "", "Treasury/stock before approval not measured."),
    "TC-SALE-SC-26": ("Out of Stock, Loss, Stock Qty, Company, Profit Margin and Rack ON together: search, cart, checkout and two sales worked without errors.", "", "", "Other combinations not run."),
    "TC-SALE-CA-01": ("Queue count 1, 'Sent by Training Client', Tk 100.00, 1 item; but the sale was already Paid in Sale Record.", "BUG-SALE-021", "", ""),
    "TC-SALE-CA-02": ("Cashier Complete Sale: toast 'SALE_20261027_10 has been checked out successfully'; queue 0; no duplicate row in Sale Record (10 rows).", "", "", "Voucher/receipt and stock not verified."),
    "TC-SALE-CA-11": ("Before approval Sale Record listed the sale as Paid and the tiles included it.", "BUG-SALE-021", "", ""),
})

ACTUAL.update({
    "TC-SALE-SC-14": ("Price 7.32 (= FEFO cost) completed as #SALE_20261027_14 (Tk 15 after round-off, profit Tk 0.36); 7.31 blocked with 'below cost is not allowed'.", "", "", ""),
    "TC-SALE-SC-16": ("Allow Loss Sale OFF: Tk 10 less 40 % line discount (net 6 < cost 7.32) completed as #SALE_20261027_15, bill Tk 12, profit Tk -2.64.", "BUG-SALE-023", "", "2026-10-29 automated re-check: a 10 % line discount to net 4.50 (below cost) WAS blocked (400 'below cost'), so the bug may depend on the discount size; re-check the 40 % case by hand."),
    "TC-SALE-CK-04": ("Discount Tk 10 on Tk 100 -> Discount Amount Tk 10.00, Final Tk 90, Paid 90; sale #SALE_20261027_11 shows '-Tk 10 disc', Tk 90.", "", "", ""),
    "TC-SALE-CK-05": ("Tk 101 on a Tk 100 bill: 'Discount Amount Tk 101.00', Final Tk 0, no message; -1 ignored silently.", "BUG-SALE-024", "", "100 (= total) gives Final 0."),
    "TC-SALE-CK-15": ("Paid -5 ignored (Total Paid 100); 12.345 -> Paid 12.35 and Due 87.66; 1e9 accepted; text/blank -> Paid 0; no messages.", "BUG-SALE-024", "", ""),
    "TC-SALE-CK-18": ("Cash Received 120 on Final 90 -> Return Amount Tk 30.00; 90 / 50 / -10 -> Tk 0.00; saved sale #11 Paid Tk 90 (no advance).", "", "", ""),
    "TC-SALE-CK-19": ("'QA Walk-in 017' accepted in Walk in Customer Detail.", "", "", "Invalid phone not run."),
    "TC-SALE-CK-25": ("Double-click Complete Sale created #SALE_20261027_12 and #SALE_20261027_13 (both Tk 50, 04:25 pm).", "BUG-SALE-022", "", ""),
    "TC-SALE-CK-27": ("Reload of /sale-checkout kept the cart; browser Back returned to /sale with the cart intact.", "", "", ""),
    "TC-SALE-CK-28": ("/sale-checkout with an empty cart shows 'Cart is Empty - There is nothing to ...'.", "", "", ""),
    "TC-SALE-CK-30": ("Note textarea stops at 150 characters (counter 150/150).", "", "", "0 / 1 / 151 not run separately."),
    "TC-SALE-HS-04": ("Held sale 1 (1 pc, Tk 50), sold another sale, then resumed hold 1: cart restored with 1 pc Tk 50.", "", "", ""),
    "TC-SALE-HS-06": ("Delete icon -> 'Delete this held sale? ... Keep it / Yes, delete'; Keep it left 2; Yes, delete -> 1.", "", "", ""),
    "TC-SALE-HS-07": ("Two holds listed (Hold Id 1 and 2, time, items, Tk) with 'Total Hold List 2' and 'Clear all'.", "", "", "Three holds not run."),
})

ACTUAL.update({
    "TC-SALE-SC-03": ('Toggled Stock Qty, pressed Cancel: toggle back OFF, no PUT sent, page stays.', '', '', ''),
    "TC-SALE-SC-04": ('Toggled a switch, navigated to Loyalty Config and back: change not saved, no warning dialog.', '', '', 'No unsaved-changes prompt.'),
    "TC-SALE-SC-05": ('Double-click Save Changes: two PUT requests and two success toasts.', 'BUG-SALE-031', '', ''),
    "TC-SALE-SC-07": ('Kiayada Schmidt Pharmacy: 0 customers and its own empty loyalty page; Manik Pharma: 4 customers, loyalty 100/10/5/20.', '', '', 'Both configs were at defaults, so only customers/loyalty prove the scope.'),
    "TC-SALE-SC-08": ('Business Type Wholesale saved (PUT businessType WHOLESALE); POS default unit became Box; restored to Retail and verified after reload.', '', '', ''),
    "TC-SALE-LC-02": ('100 / 10 / 50 / 500 saved (PUT payload as typed) and shown after reload.', '', '', ''),
    "TC-SALE-LC-03": ('All values 0 saved with the success toast (program off).', 'BUG-SALE-058', '', 'Answer 4: Earning 0 is fine, Redemption 0 must be rejected; Apply-disabled state at POS not yet verified.'),
    "TC-SALE-LC-04": ("-5 and -1 sent as 0 / 0 with a success toast; 'abc' -> 'Earning Rule is required'; 2.5 saved; 1e9 typed accepted in the box.", 'BUG-SALE-025', '', ''),
    "TC-SALE-LC-05": ("Min 600 / Max 500: request sent, server answered 'Minimum redeem point must not be greater than maximum redeem point'.", '', '', ''),
    "TC-SALE-LC-06": ('Typed 7, pressed Cancel: previous values shown.', '', '', ''),
    "TC-SALE-CU-04": ('QA Due Cust: address, Due Tk 500, discount 5 %, due date 2026-10-20 created; list shows Due Tk 500; tiles Due (1) Tk 500 after reload.', '', '', 'Past due date accepted (BUG-SALE-036).'),
    "TC-SALE-CU-07": ("Same phone 1700000003 -> 'Customer already exist with phoneNumber : +8801700000003'; 01521503629 -> same error for Manik Hossain.", '', '', ''),
    "TC-SALE-CU-08": ("Spaces only -> 'Customer name must not be blank'; 300 chars -> 'must not exceed 255 characters'; Bangla name created; '<img onerror>' name stored and rendered as text.", '', '', ''),
    "TC-SALE-CU-10": ("Due 500 created from the form; Advance 300 created through Add Payment on a zero-balance customer (preview 'After this payment Advance Tk 300').", '', '', 'Negative opening balance not run.'),
    "TC-SALE-CU-11": ('Due Payment Date 2026-10-20 (past) saved without any message.', 'BUG-SALE-036', '', ''),
    "TC-SALE-CU-12": ("After Cancel and reopen the drawer still showed 'Leak Check' / 1700000008.", 'BUG-SALE-027', '', ''),
    "TC-SALE-CU-13": ("Double-click Confirm sent 2 create requests: one customer created, second returned 'already exist' toast.", '', '', ''),
    "TC-SALE-CU-16": ("11 customers: page 1 shows 'Showing 1-10 of 11', Next shows 11-11, Previous returns; sizes 10/20/50/100.", '', '', 'Go to not run.'),
    "TC-SALE-CU-17": ("Edit: name 'QA Edited One', discount 7, Active off saved (PUT customers/update); list shows Inactive; editing QA Due Cust left Due at Tk 400.", '', '', ''),
    "TC-SALE-CU-19": ('Payment 300 on a customer with balance 0: preview Advance Tk 300 and POST customer-payments/create accepted.', '', '', 'Resulting balance row not re-read.'),
    "TC-SALE-CU-22": ('Bad Debts Tk 100 with CASH and no note saved; customer Due 500 -> 400 (Dashboard Customer Due Tk 400).', 'BUG-SALE-028', '', ''),
    "TC-SALE-CU-23": ("Not executed: activating loyalty on a customer sends an SMS OTP to that customer's phone.", '', '', 'Manik Hossain was already activated by the tester.'),
    "TC-SALE-CU-24": ('After the full return of #18 the row still reads 6 orders / Tk 14,394 and 80 points.', 'BUG-SALE-026', '', ''),
    "TC-SALE-CU-25": ('Row menu: View Details, Customer Ledger, Payment History, Edit (no Delete). Edit > Active off deactivated a customer.', '', '', 'Customer with history not deactivated.'),
    "TC-SALE-PC-03": ("'estradiol' lists products by generic (ANGELA, CEPTIVA, CLEO 35 ...) and TEST PRODUCT; 'oral powder' lists by dosage form.", '', '', ''),
    "TC-SALE-PC-14": ('TEST PRODUCT 2 pc 10 % then 1 pc: one line, Qty 1, Tk 50.', 'BUG-SALE-035', '', ''),
    "TC-SALE-PC-15": ('Edit icon loads qty/price into the form with a Save Changes button; Qty 3 saved, line Tk 150.', '', '', ''),
    "TC-SALE-PC-17": ('3-C 2 x 35 + 3 BION 1.50 + 100% 40 + TEST 50 = Total Price Tk 161.50, Cart Items 4.', '', '', ''),
    "TC-SALE-PC-19": ('Second tab showed the same server cart; item added there appears in tab 1 after reload (no live sync).', '', '', ''),
    "TC-SALE-PC-22": ('3-C (expiry 1 Jan 1970) sold: #SALE_20261027_21, no warning.', 'BUG-SALE-030', '', ''),
    "TC-SALE-PC-23": ('Tab order from Product: Qty, Unit, Price, Discount, Discount type, Add to Cart.', '', '', ''),
    "TC-SALE-PC-24": ('390 px: Sale Mode wraps one letter per line, cart crushed; 768 and 1920 px have no horizontal overflow.', 'BUG-SALE-032', '.playwright-mcp/pos-mobile.png', ''),
    "TC-SALE-CK-07": ('161.50 - 16.15 = 145.35 -> Round Off -0.35 -> 145.00; 161.50 -> Round Off +0.50 -> 162.00; 2.40 -> 2.00.', '', '', ''),
    "TC-SALE-CK-08": ('Total 161.50, overall 10 % = 16.15, round -0.35, Final Tk 145.00.', '', '', 'Loyalty term not combined.'),
    "TC-SALE-CK-14": ("Walk-in, paid 0 on Tk 190: 'Payment Shortfall - Settlement Choice' with Less & Sale / Discount for the whole Tk 190.", '', '', 'Completion not run.'),
    "TC-SALE-CK-17": ("Card commission 2 %: 'Card Commission Tk 3.98', Final 145 -> 149, Total Paid 199.", '', '', '3.98 = 2 % grossed up on the card amount; confirm intended base.'),
    "TC-SALE-CK-22": ('QA Due Cust (5 %) selected: Discount box empty.', 'BUG-SALE-029', '', ''),
    "TC-SALE-CK-23": ("Add New Customer on checkout: 'QA Inline Cust' created and selected automatically.", '', '', ''),
    "TC-SALE-CK-24": ('Quick Print ticked (remembered between visits): sale completed and a print iframe was created.', '', '', 'Printed output not verified.'),
    "TC-SALE-CK-26": ("POST /sales/... aborted: toast 'Network Error', checkout kept, Complete Sale re-enabled, no sale created.", '', '', ''),
    "TC-SALE-CK-29": ('Two tenders 145 + 50 on a Tk 145 bill: Total Paid 195 and the Excess Payment dialog on Complete.', '', '', ''),
    "TC-SALE-LY-01": ('Manik Hossain bought Tk 1,050 (earning 100 Tk = 1 pt): points 0 -> 10; Tk 5,000 -> +50; Tk 8,000 -> +80.', '', '', ''),
    "TC-SALE-LY-02": ('A walk-in checkout shows no loyalty block.', '', '', ''),
    "TC-SALE-LY-04": ("60 points -> OTP SMS -> Verified -> 'Loyalty Discount Tk 6.00, 60 points applied', Final 194; after the sale points 0.", '', '', 'Redemption sale earned no point on Tk 194.'),
    "TC-SALE-LY-05": ("Wrong code 000000 -> 400 'Invalid OTP. Please try again.'; Resend code sent a new SMS.", '', '', '3-minute expiry not run; Undo then Apply again sends another SMS.'),
    "TC-SALE-LY-06": ("10 points (min 50): no Apply button; 60 points: 'Apply Max Loyalty Points' shown.", '', '', 'No explanatory message.'),
    "TC-SALE-LY-07": ('Max 20 / min 5: 80 points available, Apply Max applied only 20 points = Tk 2.00 (60 available after).', '', '', ''),
    "TC-SALE-LY-08": ('No manual points input exists (Apply Max only).', '', '', ''),
    "TC-SALE-LY-10": ('After the full return of the redeemed sale the 60 redeemed points were not restored (80 points) and Total Spent was unchanged.', 'BUG-SALE-026', '', ''),
    "TC-SALE-LY-11": ('No audit/security log screen is exposed in the UI.', '', '', ''),
    "TC-SALE-CA-02": ("Cashier Complete Sale: 'SALE_20261027_10 has been checked out successfully'; queue 0; no duplicate row.", '', '', ''),
    "TC-SALE-CA-03": ('Cashier set Discount 10 % on #25 (panel Final Tk 90) and completed; Sale Record shows Bill Tk 100, Paid Tk 100, no discount.', 'BUG-SALE-034', '', ''),
    "TC-SALE-CA-04": ("Complete all -> confirmation -> 'Queue Cleared - 3 sales have been checked out successfully', queue 0.", '', '', ''),
    "TC-SALE-CA-05": ('Search 26, SALE_20261027_26, Training, walk, CA-A all returned 0 results (also the exact invoice number of the open sale).', 'BUG-SALE-018', '', ''),
    "TC-SALE-CA-06": ('The queue has only Complete Sale and Complete all; no reject / cancel.', 'BUG-SALE-060', '', 'Answer 9: the queue should offer reject / cancel.'),
    "TC-SALE-CA-07": ('TEST PRODUCT stock 1,08,110 -> 1,08,108 after a 2-pc pending sale.', '', '', ''),
    "TC-SALE-CA-10": ('Separate Cashier switched OFF with 3 pending sales: queue still showed 3 and Complete Sale / Complete all worked.', '', '', ''),
    "TC-SALE-RT-02": ("Sale Return search: 20261027_16 and 'Manik' list registered-customer sales; SALE_20261027_15 and 'walk' -> 'No data'.", 'BUG-SALE-018', '', ''),
    "TC-SALE-RT-04": ("Full return of #18 (4 of 4 pcs): 'Return to Customer Tk 194' = amount paid; return #20 created; refund credited as Advance (5 -> 199).", '', '', 'Per-batch stock not checked.'),
    "TC-SALE-RT-16": ("Double-click Complete Sale Return: 2 POSTs, one return (#20), toast 'Return of 4 for TEST PRODUCT exceeds the remaining 0 on this line.'", '', '', 'OBS-SALE-022.'),
    "TC-SALE-DB-06": ('Yesterday Sales Tk 0; Today / 7 / 30 days Tk 14,955; More ranges: This month ... All time; Compare shows no extra figures.', '', '', ''),
    "TC-SALE-DB-09": ('Quick Links Sale, Inventory, Sale Return, Cash Closer point to /sale, /inventory, /sale-return, /accounts/cash-closer.', '', '', ''),
    "TC-SALE-NF-07": ('A customer name containing an img onerror tag was listed as plain text; window.__xss stayed undefined.', '', '', 'Checkout and Sale Record rendering not checked.'),
    "TC-SALE-NF-11": ('7 visible controls without accessible name (segmented radios, unit select).', 'BUG-SALE-033', '', ''),
})

ACTUAL.update({
    "TC-SALE-HS-08": ('Hold Current Sale on the checkout screen returned to /sale with one hold (2 items, Tk 160); resume and checkout showed the overall 10 % discount again.', '', '', 'Customer retention not tested (walk-in).'),
    "TC-SALE-CK-06": ('3-C 2 x 35 + TEST PRODUCT 2 x 50 (10 % line): overall 10 % gave Discount Amount Tk 16.00 (on 160) and Final Tk 144.', 'BUG-SALE-037', '', ''),
    "TC-SALE-IV-04": ('1 box of TEST PRODUCT (Tk 500): stock 1,08,101 pcs -> 1,08,091 pcs (10,810.1 -> 10,809.1 box).', '', '', ''),
    "TC-SALE-IV-06": ("NAPA 2 pcs from 0 stock: stock -2; cost/profit 'Pending'.", 'BUG-SALE-041', '', ''),
    "TC-SALE-IV-08": ('Return preview of #27: TEST PRODUCT 2 pcs Tk 81, 3-C 2 pcs Tk 63 = 144.', '', '', ''),
    "TC-SALE-IV-10": ('The overall discount was applied to the line-discounted item as well.', 'BUG-SALE-037', '', ''),
    "TC-SALE-IV-12": ('Two tabs clicking Complete Sale together on one cart: two 201 responses.', 'BUG-SALE-022', '', ''),
    "TC-SALE-IV-02": ('3BIOTIC 100GM: batch 2 (later expiry, Tk 240/box) bought first, batch 1 (earlier expiry, Tk 120/box) second; selling 1 pc was costed at batch 1 per-piece cost.', '', '', 'Automated: tests/sale/stock/test_fefo_batches.py::test_sale_takes_earliest_expiry_batch (PASSED 2026-10-29).'),
    "TC-SALE-IV-03": ('Batches of 1 pc each (Tk 120 and Tk 240); selling 2 pcs took 1 pc from each batch.', '', '', 'Automated: tests/sale/stock/test_fefo_batches.py::test_sale_spills_into_next_batch (PASSED 2026-10-29). Cost per batch is checked as the line total.'),
    "TC-SALE-IV-07": ('Out of Stock Sale ON, both batches in stock, sold 2 pcs more than all stock: Sale Details Cost shows Pending for the line instead of batch cost plus fallback cost.', 'BUG-SALE-041', '', 'Automated: tests/sale/stock/test_fefo_batches.py::test_oversell_is_costed (FAILED on the bug, 2026-10-29).'),
    "TC-SALE-IV-11": ("2026-11-01 automated: 3BIOTIC with an expired batch (15 Jan 2025, Tk 120) and an active batch (Tk 240); a 1 pc sale cost Tk 120, so the expired batch was sold first (the active one remained).", 'BUG-SALE-030', '', 'tests/sale/stock/test_fefo_batches.py::test_expired_batch_is_skipped. Inventory also accepts a past expiry date without a warning.'),
    "TC-SALE-IV-14": ('2026-11-01: two batches bought (INV_20261101_10/_11), sale #157 of 1 pc took the early-expiry batch, Stock Adjust (Missing) #INV_20261101_12 emptied the rest; Product Details shows 0 batches and the Stock Adjust Record lists the adjustment. No screen shows a stock history with the sale line and invoice id.', '', '', 'Blocked on a requirement gap: where should the sale line appear in the stock history?'),
    "TC-SALE-PC-21": ('Sampled ACI products (6) all had a sale price. 2026-11-01: My Products > Add New Product refuses a product without prices (Product Type, Company, Retail and Wholesale price per box are all required), so a price-less product cannot be created from the UI; nothing was created.', '', '', 'The creation-time "price required" rule holds; the POS behaviour for a price-less product cannot be reached without a data import.'),
    "TC-SALE-LY-03": ("QA Due Cust (loyalty off) bought 3 pcs Tk 150: points '-', orders 1, spent Tk 150.", '', '', ''),
    "TC-SALE-SR-07": ("Edit Sale: qty 2 -> 1, Profit & Sale on the excess: 'Sale has been updated successfully'; row bill Tk 50, paid Tk 100, status Advance; Change History has 2 entries.", '', '', 'Status Advance for a walk-in: BUG-SALE-008.'),
    "TC-SALE-SR-08": ("Edit price to Tk 5: 'Selling TEST PRODUCT below cost is not allowed for this pharmacy'; edit of #27 (has a return): 'Sale SALE_20261027_27 is not editable'.", '', '', 'Qty 0 not run.'),
    "TC-SALE-SR-11": ("Cancel Sale on #27 (1 pc already returned) -> 'Sale has been canceled successfully', status Cancelled.", 'BUG-SALE-039', '', ''),
    "TC-SALE-SR-13": ('Not run: Cash Closer saves itself on opening.', '', '', 'OBS-SALE-011.'),
    "TC-SALE-SR-14": ('Print Receipt created a blob PDF (application/pdf, 204 x 278 pt).', '', '', 'PDF text not asserted.'),
    "TC-SALE-SR-16": ('Invoice Config (top/bottom text, Served By, Customer Name) saved then restored; receipt PDF fonts are embedded so the text was not read.', '', '', ''),
    "TC-SALE-RT-08": ('Line-discounted TEST PRODUCT: 1 pc Return Price Tk 40.50, 2 pcs Tk 81.', '', '', 'Rounding: BUG-SALE-038.'),
    "TC-SALE-NF-03": ("Replayed POST sales/create: qty -1 -> 400 'Qty must be greater than zero'; amount 0 and -10 -> 400 'Amount must be greater than zero'; tampered totalItemPrice -> recomputed (201); walk-in amount 1 of 50 -> 201 with Due Tk 49.", 'BUG-SALE-040', '', ''),
    "TC-SALE-NF-04": ('Change History shows time, action and user only.', 'BUG-SALE-042', '', ''),
    "TC-SALE-NF-05": ('12.345 -> 12.35 / 87.66; single returns of 40.50 refund 41 each.', 'BUG-SALE-038', '', ''),
    "TC-SALE-NF-06": ('Two tabs completing the same cart at once created two sales.', 'BUG-SALE-022', '', ''),
    "TC-SALE-NF-08": ('Cookies pms-token / pms-refresh-token cleared at checkout: POST -> 401, redirected to /login, no sale created.', '', '', 'No message on the login page.'),
    "TC-SALE-NF-09": ('Page ready: Dashboard 2.4 s, Sale Record (31 rows) 3.7 s, Customers 3.4 s, POS 3.4 s, product search 1.3 s.', '', '', 'Staging dev build; Firefox/WebKit cold loads took 36-40 s.'),
    "TC-SALE-NF-10": ('Firefox and WebKit: Sale Record 10 rows, POS search 5 options, add to cart, checkout total visible, no page errors.', '', '', ''),
    "TC-SALE-NF-02": ('Not run: only the Owner login is available.', '', '', ''),
    "TC-SALE-SC-09": ('Not run: needs a non-owner login.', '', '', ''),
    "TC-SALE-LC-07": ('Not run: needs a non-owner login.', '', '', ''),
    "TC-SALE-CA-08": ('Not run: needs a non-owner login.', '', '', ''),
    "TC-SALE-SR-15": ('Not run: needs a non-owner login.', '', '', ''),
})

ACTUAL.update({
    "TC-SALE-SC-28": ("Profit Margin OFF: Sale Record shows a Profit column and 'Total Profit' tile; the Cashier panel shows 'Approximate Profit Tk 85.36'; Checkout hides it.", 'BUG-SALE-043', '', ''),
    "TC-SALE-PC-26": ("TEST PRODUCT default Sale/pc Tk 6 -> per box Tk 60; typed Tk 50 per pc shows 'Sale/bx Tk 500.00'.", '', '', ''),
    "TC-SALE-CK-31": ('Summary: Total Price 170, Discount Amount 16, Round Off 0, Final 144 - the Tk 10 line discount is not shown.', 'BUG-SALE-044', '', ''),
    "TC-SALE-CK-32": ('Tender list CASH / BANK / CARD / MFS; CASH 30 + CARD 20 split completed (#SALE_20261027_07).', '', '', 'Per-tender Treasury effect not checked.'),
    "TC-SALE-CA-12": ('Cashier panel fields: Discount, Card Commission, Customer Paid + tender, Cash Received, Note; no quantity control.', 'BUG-SALE-045', '', ''),
    "TC-SALE-RT-18": ("2026-11-01 re-check: Manik Hossain's Customer Ledger still lists the same 7 hard-coded rows (#INV-31 to #PAY-CUS-37, Opening Tk 309 Cr, Closing Tk 209 Cr) and none of his 6 real sales or any return.", 'BUG-SALE-007', '', ''),
    "TC-SALE-NF-12": ('2026-11-01: no audit / security log screen anywhere (all sidebar groups swept, /audit-log, /activity-log, /logs, /security-log are 404, User List has only Last Active).', 'BUG-SALE-061', '', ''),
})

ACTUAL.update({
    "TC-SALE-SC-29": ("Rack ON: cart header gets 'Rack No' with A1; the dropdown option has no rack.", 'BUG-SALE-046', '', ''),
    "TC-SALE-PC-25": ('Business Type Wholesale: default unit Box; field wholesalePricePerBox = 50 (5 per pc x 10).', '', '', 'Restored to Retail.'),
    "TC-SALE-CA-13": ("Approve SALE_20261028_02: toast 'checked out successfully'; no print iframe, popup or Print button.", 'BUG-SALE-050', '', ''),
    "TC-SALE-SR-17": ("Change History drawer: only a 'Search by change date' input; an entry expands to Field Name / From / To.", '', '', 'API edit/delete not attempted.'),
    "TC-SALE-SR-18": ("Pay Due Tk 10 CASH on #04: 'Payment has been recorded successfully', drawer closes, nothing to print.", 'BUG-SALE-049', '', ''),
    "TC-SALE-RT-17": ('QA Due Cust (Due 400) returned 1 of 3 pcs (Tk 50): Return Checkout has no method options; customer Due became Tk 350.', 'BUG-SALE-059', '', 'Answer 7: the seller should choose Cash or reduce Due. Total Spent stayed Tk 150 (BUG-SALE-026).'),
    "TC-SALE-NF-04": ("Expanding the 'Edit' entry of #24 lists Field Name / From / To: Total Price Tk 100 -> 50, Final Price 100 -> 50, Settlement Type - -> PROFIT, Approximate Profit 85.70 -> 42.85.", '', '', 'Corrects the earlier BUG-SALE-042 (withdrawn).'),
    "TC-SALE-SR-04": ('Date range 2026-10-27 works (from/to in the URL); Status Paid -> 0 rows, Due -> 0 rows, Cancelled -> 2, Returned -> 1; payment method and channel options listed.', 'BUG-SALE-048', '', 'Sold By not run.'),
    "TC-SALE-SR-01": ('On 28 Oct the grid is empty (hidden default today filter) while the tiles show 33 sales.', 'BUG-SALE-047', '', ''),
})

ACTUAL.update({
    "TC-SALE-CU-06": ("9 digits and a '12...' prefix rejected; 11 and 14 digits are cut to the first 10 and saved/matched (+8801700000304); '0000000000' leaves the box empty; a space is stripped.", 'BUG-SALE-051', '', ''),
    "TC-SALE-CU-08": ("255 chars created, 256 rejected, 1 char and an emoji name created, spaces-only rejected; '   QA Trim   ' stored with its spaces (13 chars).", 'BUG-SALE-052', '', ''),
    "TC-SALE-CU-09": ("-1 -> 0, 'abc' -> empty/0, 100.01 -> 100, 0.01 and 100 kept; no messages.", '', '', 'OBS-SALE-029.'),
    "TC-SALE-CU-10": ('Advance 10.555 -> saved as 11; Advance 1e9 accepted; -50 sent as 0.', 'BUG-SALE-053', '', ''),
    "TC-SALE-CU-18": ('Double-click Confirm New Payment (Tk 5): 2 POSTs, 2 toasts, Due 350 -> 340.', 'BUG-SALE-055', '', ''),
    "TC-SALE-CK-14": ('Walk-in paid 0, Less & Sale: #SALE_20261028_05 Bill Tk 0 (-Tk 50 disc), profit Tk -7.15.', '', '', 'No cap or approval for a 100 % waiver.'),
    "TC-SALE-CK-19": ('Detail with 400 characters accepted; an HTML snippet stayed inert; the saved sale shows no detail.', '', '', 'BUG-SALE-054.'),
    "TC-SALE-CK-30": ('Note 0/1/149/150 kept, 151 cut to 150; the note is not shown in Sale Details.', 'BUG-SALE-054', '', ''),
    "TC-SALE-SR-12": ("Double-click 'Yes, cancel it' on #SALE_20261028_03: one cancel request, stock 1,08,091 -> 1,08,092.", '', '', ''),
    "TC-SALE-RT-05": ("Second return of an already returned quantity: 'Return of 4 for TEST PRODUCT exceeds the remaining 0 on this line.'", '', '', ''),
    "TC-SALE-PC-09": ('1 box of TEST PRODUCT deducted 10 pcs (1,08,101 -> 1,08,091).', '', '', ''),
    "TC-SALE-NF-07": ('img onerror / script strings in customer name, walk-in detail and note: no script ran, no dialog, no injected image.', '', '', ''),
    "TC-SALE-HS-02": ('Double-click Hold Current Sale left 2 holds for one cart (cleared afterwards with Clear all).', 'BUG-SALE-056', '', ''),
})

ACTUAL.update({
    "TC-SALE-CU-13": ('Double-click Confirm New Customer: 2 create requests; one customer created, the second rejected as a duplicate phone with an error toast.', 'BUG-SALE-057', '', 'Automated: tests/sale/cross_feature/test_double_submit.py.'),
    "TC-SALE-RT-16": ("Double-click Complete Sale Return: 2 POSTs, one return (#20); the second answered 'exceeds the remaining 0 on this line' and an error toast appeared.", 'BUG-SALE-057', '', 'Automated: tests/sale/cross_feature/test_double_submit.py. 2026-11-02, test_sale_return_flows.py: with a partial quantity (1 of 2 pcs) a double click created TWO returns (both 201), a duplicate refund.'),
})

ACTUAL.update({      # 2026-11-16: workbook revision with the Card Commission block (C8:C10); SRS 7.2 refund oracle
    "TC-SALE-CK-17": ("One CARD row, Tk 100 bill: 2 % -> Card Commission Tk 2.04, Round Off -0.04, Final 102, the card row re-filled to 102, Paid 102, Due 0; 1.75 % also equals the workbook rule.", '', 'tests/sale/checkout/test_checkout_card_commission.py::test_whole_bill_by_card', 'Commission = card amount x % (workbook C10 = C9 x C8); the card amount carries its own commission.'),
    "TC-SALE-CK-41": ("CARD 60 + CASH 40, commission 2 %: rows became CARD 103 + CARD 40 (row 2 locked), Paid 143 vs Final 103 (commission 2.86); re-typed 60 + 41: commission 2.02, Final 102, Paid 101, Due 1.", 'BUG-SALE-069', 'tests/sale/checkout/test_checkout_card_commission.py::test_split_card_and_cash', 'Expected commission 1.20 (2 % of the card part), Final 101.'),
    "TC-SALE-CALC-09": ('Whole bill by CARD at 1.75 %: commission 8.98, Final 513; checkout, response, Sale Details, stock, batches, Profit, Treasury and Cash Closer CARD +513 equal the model; Dashboard Sales +513 instead of 504.02.', 'BUG-SALE-070', 'tests/sale/calc/test_sale_calc_on_site.py[S09]', ''),
    "TC-SALE-CALC-10": ('CARD 150 + CASH: switching the commission on turned the CASH row into CARD; commission 9.14 (2 % of Tk 457).', 'BUG-SALE-069', 'tests/sale/calc/test_sale_calc_on_site.py[S10]', ''),
    "TC-SALE-CALC-11": ('Sale equals the model on every screen; Return to Customer = refund() rounded to a whole taka: 15 Alpha 413 (412.77), 4 Bravo 102 (101.997), both 515 (514.77).', '', 'tests/sale/calc/test_sale_calc_on_site.py[S11]', 'Nothing returned (preview only).'),
    "TC-SALE-CALC-12": ('All header and line formulas equal the pinned text on rows 13..112.', '', 'tests/sale/calc/test_sale_calc_workbook_formulas.py', 'Re-pinned 2026-11-16: the workbook moved every header cell one row down and added C8:C10 (24 checks failed before).'),
    "TC-SALE-CALC-13": ('Oracle = workbook: Final 1642, Round Off 0.192, Deficit 23, Due & Sale, Profit 343.184158416, Points 16, books Q2..Q7, U/V flags.', '', 'tests/sale/calc/test_sale_calc_oracle.py::test_oracle_equals_the_workbook_example', ''),
    "TC-SALE-CALC-14": ('Commission 3.50, Final 304, Round Off +0.50, Sale 300, profit +0.50 only; paid 300 -> Less & Sale 4.', '', 'tests/sale/calc/test_sale_calc_oracle.py::test_card_commission_is_part_of_the_final_price_but_not_of_sale_or_profit', ''),
    "TC-SALE-CALC-15": ('Below Cost and FEFO Order flags equal columns U and V.', '', 'tests/sale/calc/test_sale_calc_oracle.py', ''),
    "TC-SALE-CALC-16": ('SRS example: 1 pc of A refunds 90; full return = bill less commission; shortfall shared 3 : 1; two-batch product priced over both lines.', '', 'tests/sale/calc/test_sale_calc_oracle.py::test_refund_*', ''),
})


ACTUAL.update({      # 2026-11-19: tester's report, loyalty redemption in whole blocks
    "TC-SALE-LY-16": ("Sayed, 21 points, rule 10 points = Tk 1 (min 20, max 50), bill Tk 750: Apply Max applied all 21 points, Loyalty Discount Tk 2.10, "
                      "'Loyalty Points (0 available)', Round Off -0.40 and Due computed from Tk 2.10. Expected 20 applied, Tk 2.00, 1 left.",
                      "BUG-SALE-071", "Reported by the tester 2026-11-19; tests/sale/customer/test_loyalty_edge_cases.py::TestLoyaltyRedemptionEdges::"
                      "test_apply_max_takes_whole_blocks (needs the SMS OTP: headed, QA_LOYALTY_OTP_MANUAL=1); rule: utils/sale/sale_calc.py usable_redeem_points",
                      "The discount from points must always be whole taka."),
    "TC-SALE-LY-17": ("Sayed redeemed 21 points on a Tk 725 sale (#SALE_20261119_03; Tk 750 less 3 % and Loyalty Discount Tk 2.10, paid Tk 500 with "
                      "the Tk 205 advance, Tk 20 due): Customer List shows 0 points afterwards - the redeemed points were removed and the 7 earned "
                      "were not added. Sale Details shows only 'Loyalty Discount Tk 2.1'.",
                      "BUG-SALE-072", "Reported by the tester 2026-11-19; tests/sale/customer/test_loyalty_edge_cases.py::TestLoyaltyRedemptionEdges::"
                      "test_redeeming_sale_still_earns (needs the SMS OTP: headed, QA_LOYALTY_OTP_MANUAL=1); oracle: "
                      "tests/sale/calc/test_sale_calc_oracle.py::test_a_redeeming_sale_still_earns",
                      "Earning basis to confirm with the product owner: Final Price (report) or price before discounts (calculation rules)."),
})


ACTUAL.update({      # 2026-11-22: tranche 13, re-test of the new build in Manik Pharma B-1 / B-2
    "TC-SALE-DB-08": ("Re-test 2026-11-22 (Manik Pharma B-1): 3-C batch QA_NO_EXPIRY_1 bought without an expiry date (expiryDate null); the Dashboard Expiring Stock lists only the 6 dated batches and shows no 1 Jan 1970 date.", "", "tests/sale/dashboard/test_dashboard_reports.py::TestDashboard::test_expiring_stock_no_epoch_date; stock-batches/246099/602", "BUG-SALE-005 fixed."),
    'TC-SALE-CA-01': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`cashier/test_cashier_flow.py`).', '', 'tests/sale/cashier/test_cashier_flow.py::TestCashier::test_sent_sale_is_queued_not_paid', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-CA-03': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`cashier/test_cashier_queue_and_postings.py`, `checkout/test_high_severity_regression.py`).', '', 'tests/sale/cashier/test_cashier_queue_and_postings.py::TestCashierEdits::test_cashier_card_commission_is_applied; tests/sale/cashier/test_cashier_queue_and_postings.py::TestCashierEdits::test_cashier_changes_the_tender; tests/sale/checkout/test_high_severity_regression.py::TestHighBugs::test_cashier_discount_is_applied_on_approval', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-CA-05': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`cashier/test_cashier_queue_and_postings.py`).', '', 'tests/sale/cashier/test_cashier_queue_and_postings.py::TestCashierQueue::test_queue_search_by_invoice', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-CA-06': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`cashier/test_cashier_flow.py`).', '', 'tests/sale/cashier/test_cashier_flow.py::TestCashier::test_queue_offers_reject', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-CK-01': ("Re-test 2026-11-22 (Manik Pharma B-1/B-2): 'Round Off' missing from the summary", 'BUG-SALE-074', 'tests/sale/checkout/test_checkout_screen_and_payment.py::TestCheckoutScreen::test_summary_labels', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-CK-13': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`customer/test_customer_flows.py`).', '', 'tests/sale/customer/test_customer_flows.py::TestCustomerAtCheckout::test_due_is_labelled_due', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-CK-21': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2): Manik Hossain chosen by name and by phone: the panel shows only the name and phone, no Previous Balance / points', 'BUG-SALE-073', 'tests/sale/checkout/test_checkout_screen_and_payment.py::TestCheckoutCustomers::test_customer_picker', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-CK-22': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`customer/test_customer_flows.py`).', '', 'tests/sale/customer/test_customer_flows.py::TestCustomerAtCheckout::test_default_discount_is_applied', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-CK-30': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`checkout/test_checkout_screen_and_payment.py`).', '', 'tests/sale/checkout/test_checkout_screen_and_payment.py::TestCheckoutScreen::test_note_saved', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-CK-31': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`checkout/test_checkout_screen_and_payment.py`).', '', 'tests/sale/checkout/test_checkout_screen_and_payment.py::TestCheckoutScreen::test_line_discount_row', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-CK-38': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2): the checkout customer panel shows no Previous / New Balance', 'BUG-SALE-073', 'tests/sale/checkout/test_checkout_customer_balance.py::TestCheckoutShowsTheCustomerBalance::test_previous_balance_equals_the_customer_list[advance-100]; tests/sale/checkout/test_checkout_customer_balance.py::TestCheckoutShowsTheCustomerBalance::test_previous_balance_equals_the_customer_list[due-100]; tests/sale/checkout/test_checkout_customer_balance.py::TestCheckoutShowsTheCustomerBalance::test_previous_balance_equals_the_customer_list[zero]', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-CK-39': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2): due-100 (previous 100): paid 150: preview None, expected 0 ()', 'BUG-SALE-073', 'tests/sale/checkout/test_checkout_customer_balance.py::TestCheckoutShowsTheCustomerBalance::test_new_balance_preview[advance-100]; tests/sale/checkout/test_checkout_customer_balance.py::TestCheckoutShowsTheCustomerBalance::test_new_balance_preview[due-100]; tests/sale/checkout/test_checkout_customer_balance.py::TestCheckoutShowsTheCustomerBalance::test_new_balance_preview[zero]', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-CK-40': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2): the checkout showed no New Balance preview (zero, paid 50); the sale left 0', 'BUG-SALE-073', 'tests/sale/checkout/test_checkout_customer_balance.py::TestBalanceAfterTheSale::test_balance_after_the_sale[advance-100-paid0-due]; tests/sale/checkout/test_checkout_customer_balance.py::TestBalanceAfterTheSale::test_balance_after_the_sale[advance-100-paid100-advance]; tests/sale/checkout/test_checkout_customer_balance.py::TestBalanceAfterTheSale::test_balance_after_the_sale[advance-100-paid20-due]; tests/sale/checkout/test_checkout_customer_balance.py::TestBalanceAfterTheSale::test_balance_after_the_sale[advance-100-paid20-less]; tests/sale/checkout/test_checkout_customer_balance.py::TestBalanceAfterTheSale::test_balance_after_the_sale[advance-100-paid50-exact]; tests/sale/checkout/test_checkout_customer_balance.py::TestBalanceAfterTheSale::test_balance_after_the_sale[due-100-paid20-due]; tests/sale/checkout/test_checkout_customer_balance.py::TestBalanceAfterTheSale::test_balance_after_the_sale[due-100-paid20-less]; tests/sale/checkout/test_checkout_customer_balance.py::TestBalanceAfterTheSale::test_balance_after_the_sale[due-100-paid50-exact]; tests/sale/checkout/test_checkout_customer_balance.py::TestBalanceAfterTheSale::test_balance_after_the_sale[due-100-paid80-advance]; tests/sale/checkout/test_checkout_customer_balance.py::TestBalanceAfterTheSale::test_balance_after_the_sale[zero-paid20-due]; tests/sale/checkout/test_checkout_customer_balance.py::TestBalanceAfterTheSale::test_balance_after_the_sale[zero-paid20-less]; tests/sale/checkout/test_checkout_customer_balance.py::TestBalanceAfterTheSale::test_balance_after_the_sale[zero-paid50-exact]; tests/sale/checkout/test_checkout_customer_balance.py::TestBalanceAfterTheSale::test_balance_after_the_sale[zero-paid80-advance]', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-CK-41': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`checkout/test_checkout_card_commission.py`).', '', 'tests/sale/checkout/test_checkout_card_commission.py::TestCardCommission::test_split_card_and_cash', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-CK-42': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`checkout/test_checkout_edge_cases.py`).', '', 'tests/sale/checkout/test_checkout_edge_cases.py::TestCheckoutEdgeCases::test_card_commission_input_boundaries', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-CK-43': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`checkout/test_checkout_edge_cases.py`).', '', 'tests/sale/checkout/test_checkout_edge_cases.py::TestCheckoutEdgeCases::test_large_bill', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-CK-44': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`checkout/test_checkout_edge_cases.py`).', '', 'tests/sale/checkout/test_checkout_edge_cases.py::TestCheckoutEdgeCases::test_decimal_flat_discount_at_the_half', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-CK-45': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`checkout/test_checkout_edge_cases.py`).', '', 'tests/sale/checkout/test_checkout_edge_cases.py::TestCheckoutEdgeCases::test_largest_percentage_discount', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-CU-06': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`customer/test_customer_flows.py`).', '', 'tests/sale/customer/test_customer_flows.py::TestCustomerCreate::test_short_phone_is_rejected', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-CU-08': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`customer/test_customer_flows.py`).', '', 'tests/sale/customer/test_customer_flows.py::TestCustomerCreate::test_name_length_boundary', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-CU-10': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`customer/test_customer_loyalty.py`).', '', 'tests/sale/customer/test_customer_loyalty.py::TestCustomerMore::test_advance_opening_balance', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-CU-11': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`customer/test_customer_list_rules.py`).', '', 'tests/sale/customer/test_customer_list_rules.py::TestCustomerList::test_past_due_date', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-CU-18': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`customer/test_customer_flows.py`, `customer/test_customer_list_rules.py`).', '', 'tests/sale/customer/test_customer_flows.py::TestCustomerAccount::test_payment_reduces_due; tests/sale/customer/test_customer_list_rules.py::TestCustomerPayments::test_overpayment; tests/sale/customer/test_customer_list_rules.py::TestCustomerPayments::test_two_payments_clear_the_due', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-CU-22': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`customer/test_customer_list_rules.py`).', '', 'tests/sale/customer/test_customer_list_rules.py::TestCustomerPayments::test_bad_debt_write_off', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-CU-29': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2): a payment of Tk 0.01 was refused: None Payment amount must be greater than 0 / Payment amount must be greater than 0', 'BUG-SALE-078', 'tests/sale/customer/test_customer_balance_edge_cases.py::TestCustomerBalanceEdgeCases::test_payment_amount_boundaries', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-CU-30': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`customer/test_customer_balance_edge_cases.py`).', '', 'tests/sale/customer/test_customer_balance_edge_cases.py::TestCustomerBalanceEdgeCases::test_sale_larger_than_the_advance_crosses_into_due', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-CU-31': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`customer/test_customer_balance_edge_cases.py`).', '', 'tests/sale/customer/test_customer_balance_edge_cases.py::TestCustomerBalanceEdgeCases::test_overpayment_crosses_into_advance', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-CU-32': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`customer/test_customer_balance_edge_cases.py`).', '', 'tests/sale/customer/test_customer_balance_edge_cases.py::TestCustomerBalanceEdgeCases::test_cancel_restores_the_balance', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-CU-33': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`customer/test_customer_balance_edge_cases.py`).', '', 'tests/sale/customer/test_customer_balance_edge_cases.py::TestCustomerBalanceEdgeCases::test_return_reduces_the_due', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-CU-34': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`customer/test_customer_balance_edge_cases.py`).', '', 'tests/sale/customer/test_customer_balance_edge_cases.py::TestCustomerBalanceEdgeCases::test_edit_moves_the_due', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-HS-02': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`pos/test_hold.py`).', '', 'tests/sale/pos/test_hold.py::TestHold::test_hold_and_resume_restores_the_cart', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-IV-07': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`stock/test_fefo_batches.py`).', '', 'tests/sale/stock/test_fefo_batches.py::TestFefo::test_return_restores_the_source_batch', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-IV-10': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`checkout/test_checkout_bug_regression.py`).', '', 'tests/sale/checkout/test_checkout_bug_regression.py::TestCheckoutRegression::test_overall_discount_excludes_line_discounted_items', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-IV-11': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`stock/test_fefo_batches.py`).', '', 'tests/sale/stock/test_fefo_batches.py::TestFefo::test_expired_batch_is_skipped', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-LC-04': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`settings/test_loyalty_config.py`).', '', 'tests/settings/test_loyalty_config.py::TestLoyaltyConfig::test_text_is_not_saved', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-LC-08': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`customer/test_loyalty_edge_cases.py`).', '', 'tests/sale/customer/test_loyalty_edge_cases.py::TestLoyaltyConfigEdges::test_minimum_equal_to_maximum', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-LC-09': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`customer/test_loyalty_edge_cases.py`).', '', 'tests/sale/customer/test_loyalty_edge_cases.py::TestLoyaltyConfigEdges::test_large_values', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-LY-01': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`customer/test_customer_loyalty.py`).', '', 'tests/sale/customer/test_customer_loyalty.py::TestLoyalty::test_member_earns_points', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-LY-12': ('Not re-testable in Manik Pharma B-1/B-2: no loyalty member (needs an SMS OTP; the trial pharmacies have no SMS credit).', '', 'tests/sale/customer/test_loyalty_edge_cases.py::TestLoyaltyEarningEdges::test_earning_boundaries[100]; tests/sale/customer/test_loyalty_edge_cases.py::TestLoyaltyEarningEdges::test_earning_boundaries[199]; tests/sale/customer/test_loyalty_edge_cases.py::TestLoyaltyEarningEdges::test_earning_boundaries[99]', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-LY-13': ('Not re-testable in Manik Pharma B-1/B-2: no loyalty member (needs an SMS OTP; the trial pharmacies have no SMS credit).', '', 'tests/sale/customer/test_loyalty_edge_cases.py::TestLoyaltyEarningEdges::test_points_on_the_price_before_discount', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-LY-14': ('Not re-testable in Manik Pharma B-1/B-2: no loyalty member (needs an SMS OTP; the trial pharmacies have no SMS credit).', '', 'tests/sale/customer/test_loyalty_edge_cases.py::TestLoyaltyEarningEdges::test_smallest_earning_rule', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-LY-15': ('Not re-testable in Manik Pharma B-1/B-2: no loyalty member (needs an SMS OTP; the trial pharmacies have no SMS credit).', '', 'tests/sale/customer/test_loyalty_edge_cases.py::TestLoyaltyEarningEdges::test_card_commission_earns_no_points', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-NF-09': ("Re-test 2026-11-22 (Manik Pharma B-1/B-2): ['/dashboard: 15.8s', '/sale-record: 15.1s']", 'BUG-SALE-076', 'tests/sale/non_functional/test_sale_non_functional.py::TestNonFunctional::test_screen_load_times', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-PC-08': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`pos/test_pos_search_and_cart_input.py`).', '', 'tests/sale/pos/test_pos_search_and_cart_input.py::TestPosCartInput::test_quantity_boundaries', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-PC-13': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`pos/test_pos_search_and_cart_input.py`).', '', 'tests/sale/pos/test_pos_search_and_cart_input.py::TestPosCartInput::test_discount_boundaries', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-PC-23': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2): Enter in the price box did not add the line', 'BUG-SALE-075', 'tests/sale/pos/test_pos_search_and_cart_input.py::TestPosCartInput::test_keyboard_add', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-PC-24': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`pos/test_pos_search_and_cart_input.py`).', '', 'tests/sale/pos/test_pos_search_and_cart_input.py::TestPosCartInput::test_responsive_widths', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-RT-06': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`returns/test_sale_return.py`).', '', 'tests/sale/returns/test_sale_return.py::TestSaleReturn::test_return_beyond_remaining_is_refused', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-RT-17': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`returns/test_sale_return_flows.py`).', '', 'tests/sale/returns/test_sale_return_flows.py::TestSaleReturnFlows::test_registered_customer_refund_method_choice', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-RT-19': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2): the three refunds [47.0, 47.0, 47.0] add up to 141, but the customer paid 140 (a whole-taka rounding of each refund must not refund more, or less, than was paid)', 'BUG-SALE-079', 'tests/sale/returns/test_sale_return_edge_cases.py::TestSaleReturnEdgeCases::test_repeated_partial_returns_add_up_to_the_bill', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-RT-20': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`returns/test_sale_return_edge_cases.py`).', '', 'tests/sale/returns/test_sale_return_edge_cases.py::TestSaleReturnEdgeCases::test_return_after_edit_is_limited_to_the_edited_quantity', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-RT-21': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`returns/test_sale_return_edge_cases.py`).', '', 'tests/sale/returns/test_sale_return_edge_cases.py::TestSaleReturnEdgeCases::test_card_commission_is_not_refunded', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-RT-22': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2): refund previews {1: 50.0, 2: 100.0}, SRS 7.2 net realised price {1: 60.0, 2: 120.0} (the Tk 20 surplus was booked as profit on the lines)', 'BUG-SALE-080', 'tests/sale/returns/test_sale_return_edge_cases.py::TestSaleReturnEdgeCases::test_profit_and_sale_refund_includes_the_surplus', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-RT-23': ("Re-test 2026-11-22 (Manik Pharma B-1/B-2): '1e1' -> box '1e1', refund 50", 'BUG-SALE-020', 'tests/sale/returns/test_sale_return_edge_cases.py::TestSaleReturnEdgeCases::test_odd_quantity_text', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-RT-24': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2): 11 can be returned from a 1-box sale (refund 500)', 'BUG-SALE-077', 'tests/sale/returns/test_sale_return_edge_cases.py::TestSaleReturnEdgeCases::test_box_sale_return', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-SC-10': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`sale_config/test_sale_config_effects.py`).', '', 'tests/sale/sale_config/test_sale_config_effects.py::TestSaleConfigEffects::test_oos_off_hides_zero_stock_product', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-SC-11': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`sale_config/test_sale_config_effects.py`).', '', 'tests/sale/sale_config/test_sale_config_effects.py::TestSaleConfigEffects::test_oos_off_blocks_adding', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-SC-17': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`sale_config/test_sale_config_effects.py`).', '', 'tests/sale/sale_config/test_sale_config_effects.py::TestSaleConfigEffects::test_stock_qty_off_hides_stock', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-SC-19': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`sale_config/test_sale_config_effects.py`).', '', 'tests/sale/sale_config/test_sale_config_effects.py::TestSaleConfigEffects::test_company_off_hides_company', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-SC-29': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`sale_config/test_sale_config_effects.py`).', '', 'tests/sale/sale_config/test_sale_config_effects.py::TestSaleConfigEffects::test_rack_on_shows_rack_in_dropdown', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-SC-30': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`settings/test_sale_config_edge_cases.py`).', '', 'tests/settings/test_sale_config_edge_cases.py::TestSaleConfigEdgeCases::test_all_on_then_all_off', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-SC-31': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`settings/test_sale_config_edge_cases.py`).', '', 'tests/settings/test_sale_config_edge_cases.py::TestSaleConfigEdgeCases::test_toggle_twice_keeps_the_value', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-SC-32': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`settings/test_sale_config_edge_cases.py`).', '', 'tests/settings/test_sale_config_edge_cases.py::TestSaleConfigEdgeCases::test_save_without_change', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-SR-01': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`record/test_sale_record_views.py`).', '', 'tests/sale/record/test_sale_record_views.py::TestSaleRecordViews::test_columns_and_tiles', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-SR-02': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`record/test_sale_record.py`).', '', 'tests/sale/record/test_sale_record.py::TestSaleRecord::test_cancelled_sale_leaves_the_tiles', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-SR-03': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`record/test_sale_record_views.py`).', '', 'tests/sale/record/test_sale_record_views.py::TestSaleRecordViews::test_search_by_customer', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-SR-04': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`record/test_sale_record_views.py`).', '', 'tests/sale/record/test_sale_record_views.py::TestSaleRecordViews::test_status_filter_due', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-SR-06': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`record/test_sale_record_views.py`).', '', 'tests/sale/record/test_sale_record_views.py::TestSaleRecordViews::test_view_details_content', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-SR-19': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`record/test_sale_record_edge_cases.py`).', '', 'tests/sale/record/test_sale_record_edge_cases.py::TestSaleRecordEdgeCases::test_future_range_is_empty', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-SR-20': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`record/test_sale_record_edge_cases.py`).', '', 'tests/sale/record/test_sale_record_edge_cases.py::TestSaleRecordEdgeCases::test_start_after_end', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-SR-21': ("Re-test 2026-11-22 (Manik Pharma B-1/B-2): searching for SALE_20261122_14 did not find it: 'sale_20261122_14' -> []; ' SALE_20261122_14 ' -> []; '20261122_14' -> []", 'BUG-SALE-081', 'tests/sale/record/test_sale_record_edge_cases.py::TestSaleRecordEdgeCases::test_search_variants_find_the_sale', 'Re-test of the new build, tranche 13.'),
    'TC-SALE-SR-22': ('Re-test 2026-11-22 (Manik Pharma B-1/B-2, new build): every automated check passed (`record/test_sale_record_edge_cases.py`).', '', 'tests/sale/record/test_sale_record_edge_cases.py::TestSaleRecordEdgeCases::test_cancel_leaves_the_tiles', 'Re-test of the new build, tranche 13.'),
})


ACTUAL.update({      # 2026-11-23: walk-in overpayment rule (Overpaid)
    'TC-SALE-CK-10': ("Re-test 2026-11-23 (Manik Pharma B-1): walk-in Tk 50 bill paid Tk 80, Profit & Sale -> #SALE_20261123_01 status Advance (expected Overpaid), profit Tk 48.20 (expected Tk 78.20 with the Tk 30 extra). Tester's SALE_20261122_08 (Tk 500, paid Tk 700): Advance.", 'BUG-SALE-008', 'tests/sale/checkout/test_high_severity_regression.py::TestHighBugs::test_walk_in_overpayment_is_not_an_advance; tests/sale/checkout/test_checkout_matrix.py::TestWalkInDiscountMatrix::test_more_payment_after_discount', "Product owner 2026-11-23: a walk-in overpayment is Profit & Sale, status Overpaid, the extra counts in the sale's profit."),
    'TC-SALE-CK-20': ("Re-test 2026-11-23 (Manik Pharma B-1): walk-in Tk 50 bill paid Tk 80, Profit & Sale -> #SALE_20261123_01 status Advance (expected Overpaid), profit Tk 48.20 (expected Tk 78.20 with the Tk 30 extra). Tester's SALE_20261122_08 (Tk 500, paid Tk 700): Advance.", 'BUG-SALE-008', 'tests/sale/checkout/test_high_severity_regression.py::TestHighBugs::test_walk_in_overpayment_is_not_an_advance; tests/sale/checkout/test_checkout_matrix.py::TestWalkInDiscountMatrix::test_more_payment_after_discount', "Product owner 2026-11-23: a walk-in overpayment is Profit & Sale, status Overpaid, the extra counts in the sale's profit."),
    'TC-SALE-IV-13': ("Re-test 2026-11-23 (Manik Pharma B-1): walk-in Tk 50 bill paid Tk 80, Profit & Sale -> #SALE_20261123_01 status Advance (expected Overpaid), profit Tk 48.20 (expected Tk 78.20 with the Tk 30 extra). Tester's SALE_20261122_08 (Tk 500, paid Tk 700): Advance.", 'BUG-SALE-008', 'tests/sale/checkout/test_high_severity_regression.py::TestHighBugs::test_walk_in_overpayment_is_not_an_advance; tests/sale/checkout/test_checkout_matrix.py::TestWalkInDiscountMatrix::test_more_payment_after_discount', "Product owner 2026-11-23: a walk-in overpayment is Profit & Sale, status Overpaid, the extra counts in the sale's profit."),
    'TC-SALE-CK-35': ('Re-test 2026-11-23 (Manik Pharma B-1): Tk 180 (line 10 %) and Tk 175 (general Tk 25) bills paid Tk 20 more, Profit & Sale: paymentStatus ADVANCE (expected OVERPAID); the Tk 20 only in adjustedProfit, approximateProfit 176.4 / 171.4.', 'BUG-SALE-008', 'tests/sale/checkout/test_high_severity_regression.py::TestHighBugs::test_walk_in_overpayment_is_not_an_advance; tests/sale/checkout/test_checkout_matrix.py::TestWalkInDiscountMatrix::test_more_payment_after_discount', "Product owner 2026-11-23: a walk-in overpayment is Profit & Sale, status Overpaid, the extra counts in the sale's profit."),
})


ACTUAL.update({      # 2026-11-23: Sale Record search (BUG-SALE-018)
    'TC-SALE-SR-03': ("Re-test 2026-11-23 (Manik Pharma B-1, range 15-23 Nov): searching the sale id SALE_20261123_03 (also #id, 20261123_03, lower case) returns 0 sales and Tk 0 cards; 'Walk-in Customer' / 'walk' return nothing; a customer name or phone works.", 'BUG-SALE-018', 'tests/sale/record/test_sale_record_edge_cases.py::test_search_variants_find_the_sale; ::test_search_walk_in_customer', "Tester's report 2026-11-23 (SALE_20261122_08 -> Total Sales (0)). BUG-SALE-081 closed as a duplicate of BUG-SALE-018."),
    'TC-SALE-SR-21': ("Re-test 2026-11-23 (Manik Pharma B-1, range 15-23 Nov): searching the sale id SALE_20261123_03 (also #id, 20261123_03, lower case) returns 0 sales and Tk 0 cards; 'Walk-in Customer' / 'walk' return nothing; a customer name or phone works.", 'BUG-SALE-018', 'tests/sale/record/test_sale_record_edge_cases.py::test_search_variants_find_the_sale; ::test_search_walk_in_customer', "Tester's report 2026-11-23 (SALE_20261122_08 -> Total Sales (0)). BUG-SALE-081 closed as a duplicate of BUG-SALE-018."),
    'TC-SALE-SR-23': ("Re-test 2026-11-23 (Manik Pharma B-1): 'Walk-in Customer' and 'walk' return 0 sales, with walk-in sales in the range.", 'BUG-SALE-018', 'tests/sale/record/test_sale_record_edge_cases.py::test_search_variants_find_the_sale; ::test_search_walk_in_customer', "Tester's report 2026-11-23 (SALE_20261122_08 -> Total Sales (0)). BUG-SALE-081 closed as a duplicate of BUG-SALE-018."),
})


ACTUAL.update({      # 2026-11-23: loss sale through a discount (BUG-SALE-023)
    'TC-SALE-SC-16': ('Re-test 2026-11-22 (Manik Pharma B-2): TEST PRODUCT priced above cost with a 50 % line discount was added and the sale completed (201), profit Tk -0.80. Tester 2026-11-23: A4 Tk 250/box less 100 % -> cart Price Tk 0.00, no error.', 'BUG-SALE-023', 'tests/sale/checkout/test_checkout_bug_regression.py::TestCheckoutRegression::test_line_discount_cannot_take_price_below_cost', "Tester's report 2026-11-23 (A4 Tk 250/box less 100 % -> cart Tk 0.00)."),
    'TC-SALE-SC-36': ("Tester's report 2026-11-23: A4 2 box at Tk 250/box less 100 % -> line added at Price Tk 0.00 (Tk 500.00 struck through), Total Price Tk 0.00, no error, no disabled button; loss about Tk 316.83. 50 % gives the same.", 'BUG-SALE-023', 'Tester report 2026-11-23', "Tester's report 2026-11-23 (A4 Tk 250/box less 100 % -> cart Tk 0.00)."),
    'TC-SALE-SC-42': ('Re-test 2026-11-22 (Manik Pharma B-2): POST sales/create with a line netting below cost -> 201, approximateProfit -0.80.', 'BUG-SALE-023', 'tests/sale/checkout/test_checkout_bug_regression.py::TestCheckoutRegression::test_line_discount_cannot_take_price_below_cost', "Tester's report 2026-11-23 (A4 Tk 250/box less 100 % -> cart Tk 0.00)."),
})


ACTUAL.update({      # 2026-11-23: expired batch (BUG-SALE-030)
    'TC-SALE-PC-22': ('Re-test 2026-11-23 (Manik Pharma B-1): 3 BION (only batch expired 1 Jan 2024, 60 pcs) is not offered with Out of Stock Sale OFF; with it ON the POS shows 0 pcs and 1 pc is sold as an out-of-stock sale while the expired batch keeps 60 pcs. Expired stock is not sold.', '', 'tests/sale/checkout/test_high_severity_regression.py::TestHighBugs::test_expired_batch_is_not_sold_silently; stock-batches API', 'BUG-SALE-030 fixed. Side finding: BUG-SALE-082 (My Products counts the expired pieces).'),
})


ACTUAL.update({      # 2026-11-23: same product twice (as designed)
    'TC-SALE-PC-14': ('Adding TEST PRODUCT 1 pc and then 2 pcs leaves one cart line of 2 pcs (Tk 100): the line is replaced, as designed (answer 13).', '', 'tests/sale/pos/test_pos_search_and_cart_input.py::TestPosCartInput::test_same_product_twice', 'BUG-SALE-035 closed as designed (product owner 2026-11-23).'),
})


ACTUAL.update({      # 2026-11-23: overall discount excludes line-discounted items (BUG-SALE-037)
    'TC-SALE-CK-06': ('Re-test 2026-11-23 (Manik Pharma B-1): 3-C 2 x Tk 400 + TEST PRODUCT 2 x Tk 50 less 10 %: overall 10 % -> General Discount Tk 80, overall Tk 50 -> Tk 50, both from the line without a line discount; the discounted line stays Tk 90. Same result whichever product is added first.', '', 'tests/sale/checkout/test_checkout_bug_regression.py::TestCheckoutRegression::test_overall_discount_excludes_line_discounted_items', 'BUG-SALE-037 fixed.'),
    'TC-SALE-IV-10': ('Re-test 2026-11-23 (Manik Pharma B-1): 3-C 2 x Tk 400 + TEST PRODUCT 2 x Tk 50 less 10 %: overall 10 % -> General Discount Tk 80, overall Tk 50 -> Tk 50, both from the line without a line discount; the discounted line stays Tk 90. Same result whichever product is added first.', '', 'tests/sale/checkout/test_checkout_bug_regression.py::TestCheckoutRegression::test_overall_discount_excludes_line_discounted_items', 'BUG-SALE-037 fixed.'),
})


ACTUAL.update({      # 2026-11-23: walk-in shortfall / pre-filled paid (BUG-SALE-040, BUG-SALE-083)
    'TC-SALE-CK-46': ('Re-test 2026-11-23 (Manik Pharma B-1): Complete Sale 0.4 s after the checkout opened (Customer Paid showed 50, Due 0) -> request payments [] -> walk-in sale saved as Due Tk 50; after 3 s -> Paid.', 'BUG-SALE-083', 'tests/sale/checkout/test_checkout_bug_regression.py::TestCheckoutRegression::test_prefilled_paid_is_sent', 'Found while re-testing BUG-SALE-040.'),
})


ACTUAL.update({      # 2026-11-23: profit with Profit Margin OFF (BUG-SALE-043)
    'TC-SALE-SC-28': ("Re-test 2026-11-23 (Manik Pharma B-1, Profit Margin OFF): Cashier panel 'Approximate Profit Tk 48.20' for the queued sale; Sale Record Profit column and 'Total Profit Tk 1,167' card; Sale Details Profit column. Checkout hides profit (correct).", 'BUG-SALE-043', 'tests/sale/sale_config/test_sale_config_views.py::TestConfigViews::test_profit_hidden_in_sale_record; ::test_profit_hidden_in_cashier_panel', 'Still open.'),
})


ACTUAL.update({      # 2026-11-23: return / cancel of a walk-in overpayment
    'TC-SALE-RT-22': ('Re-test 2026-11-23 (Manik Pharma B-1): walk-in paid Tk 120 on Tk 100 (Profit & Sale): refund preview 1 pc Tk 50, 2 pcs Tk 100 - the Tk 20 extra is not given back (expected Tk 60 / Tk 120).', 'BUG-SALE-080', 'tests/sale/returns/test_sale_return_edge_cases.py::TestSaleReturnEdgeCases::test_profit_and_sale_refund_includes_the_surplus', 'Product owner rule 2026-11-23 (answer 14).'),
    'TC-SALE-SR-28': ('2026-11-23 (Manik Pharma B-1): walk-in paid Tk 120 on Tk 100 (Profit & Sale), then Cancel Sale: Dashboard CASH +120 on the sale and -120 on the cancel - everything paid is given back.', '', 'tests/sale/record/test_sale_record_edge_cases.py::TestSaleRecordEdgeCases::test_cancel_profit_and_sale_refunds_all_paid', 'Product owner rule 2026-11-23 (answer 14).'),
})


ACTUAL.update({      # 2026-11-23: cashier Edit Items (BUG-SALE-045)
    'TC-SALE-CA-12': ('Re-test 2026-11-23 (Manik Pharma B-1): Cashier > Edit Items, 1 pc -> 3 pcs, Update Sale (PUT sales/update 200); the queue shows Tk 150 and the approved sale #SALE_20261123_25 is Tk 150, Paid.', '', 'tests/sale/cashier/test_cashier_flow.py::TestCashier::test_cashier_can_edit_quantity', 'BUG-SALE-045 fixed.'),
})


ACTUAL.update({      # 2026-11-23: edit to quantity 0 (BUG-SALE-062)
    'TC-SALE-SR-08': ('Re-test 2026-11-23 (Manik Pharma B-1): Edit Sale, quantity 0 on the only line, Save Changes: the line stays 2 pcs / Tk 100 (no message); Update Sale saves it unchanged - the bill stays Tk 100, Paid.', '', 'tests/sale/record/test_sale_record_actions.py::TestSaleRecordActions::test_edit_to_zero_quantity', 'BUG-SALE-062 fixed; the refusal shows no message.'),
})


ACTUAL.update({      # 2026-11-24: customer paging (BUG-SALE-065)
    'TC-SALE-CU-16': ("Re-test 2026-11-24 (Manik Pharma B-1): 40 customers incl. 12 named 'QA Same Name Paging' across the page 3/4 break; at 10 per page each appears once (no repeats, no gaps); page 2 stable; sizes 10/20/50 and the last page agree.", '', 'tests/sale/customer/test_customer_list_rules.py::TestCustomerList::test_paging', 'BUG-SALE-065 fixed.'),
})


ACTUAL.update({      # 2026-11-24: Sale Record VIEW-only update API (BUG-SALE-067)
    'TC-SALE-SR-15': ('Re-test 2026-11-24 (Manik Pharma B-1 / B-2 and 598, staff user with only Sale Record VIEW): PUT sales/cancel -> 403, PUT sales/update -> 400 (expected 403); with VIEW + EDIT + DELETE both get past the permission check.', 'BUG-SALE-067', 'tests/user_management/permissions/test_sale_screens_by_role.py::TestSaleScreensByRole::test_view_only_cannot_cancel_or_edit', 'Staff: John Doe (B-1), Rahmana Begum (B-2); QA_STAFF_LABEL=b1/b2, QA_STAFF_ROLE=Pharmacist.'),
})


ACTUAL.update({      # 2026-11-24: Sale CREATE role (BUG-SALE-068, BUG-SALE-066)
    'TC-SALE-NF-02': ('Re-test 2026-11-24 (Manik Pharma B-1, staff John Doe): role with only Sale CREATE -> /sale is the 403 page and /cashier opens the queue; Sale CREATE + Sale Record VIEW -> /cashier opens too.', 'BUG-SALE-068', 'tests/user_management/permissions/test_sale_screens_by_role.py::TestSaleScreensByRole::test_role_matrix[pos-only]', 'Also BUG-SALE-066.'),
    'TC-SALE-CA-08': ('Re-test 2026-11-24 (Manik Pharma B-1, staff John Doe): role with only Sale CREATE -> /sale is the 403 page and /cashier opens the queue; Sale CREATE + Sale Record VIEW -> /cashier opens too.', 'BUG-SALE-066', 'tests/user_management/permissions/test_sale_screens_by_role.py::TestSaleScreensByRole::test_salesperson_cannot_use_the_cashier', ''),
})


ACTUAL.update({      # 2026-11-24: balance panel for a zero-balance customer (BUG-SALE-073)
    'TC-SALE-CK-21': ('Re-test 2026-11-24 (Manik Pharma B-1): zero-balance customer - no Previous / New Balance and no preview for any payment; a Due-100 customer loses the New Balance when it would be 0; Advance / Due customers show both. The saved balance is right.', 'BUG-SALE-073', 'tests/sale/checkout/test_checkout_customer_balance.py; test_checkout_screen_and_payment.py::TestCheckoutCustomers::test_customer_picker', 'Still open.'),
    'TC-SALE-CK-38': ('Re-test 2026-11-24 (Manik Pharma B-1): zero-balance customer - no Previous / New Balance and no preview for any payment; a Due-100 customer loses the New Balance when it would be 0; Advance / Due customers show both. The saved balance is right.', 'BUG-SALE-073', 'tests/sale/checkout/test_checkout_customer_balance.py; test_checkout_screen_and_payment.py::TestCheckoutCustomers::test_customer_picker', 'Still open.'),
    'TC-SALE-CK-39': ('Re-test 2026-11-24 (Manik Pharma B-1): zero-balance customer - no Previous / New Balance and no preview for any payment; a Due-100 customer loses the New Balance when it would be 0; Advance / Due customers show both. The saved balance is right.', 'BUG-SALE-073', 'tests/sale/checkout/test_checkout_customer_balance.py; test_checkout_screen_and_payment.py::TestCheckoutCustomers::test_customer_picker', 'Still open.'),
    'TC-SALE-CK-40': ('Re-test 2026-11-24 (Manik Pharma B-1): zero-balance customer - no Previous / New Balance and no preview for any payment; a Due-100 customer loses the New Balance when it would be 0; Advance / Due customers show both. The saved balance is right.', 'BUG-SALE-073', 'tests/sale/checkout/test_checkout_customer_balance.py; test_checkout_screen_and_payment.py::TestCheckoutCustomers::test_customer_picker', 'Still open.'),
})


ACTUAL.update({      # 2026-11-24: zero summary rows hidden on purpose (BUG-SALE-074)
    'TC-SALE-CK-01': ('Re-test 2026-11-24 (Manik Pharma B-1): the summary shows Total Items, Total Price, Final Price, Total Paid and Due; General Discount and Round Off are hidden while 0, as intended (answer 15), and appear when they have a value.', '', 'tests/sale/checkout/test_checkout_screen_and_payment.py::TestCheckoutScreen::test_summary_labels', 'BUG-SALE-074 closed as designed.'),
})


ACTUAL.update({      # 2026-11-24: Sale Record search by id (BUG-SALE-018)
    'TC-SALE-SR-21': ("Re-test 2026-11-24 (Manik Pharma B-1): the exact id, lower case, padded, without SALE_ and with # all return 0 rows (GET sales/602?searchKey=... 200, empty); 'Walk-in Customer' returns 0; a registered customer's name works.", 'BUG-SALE-018', 'tests/sale/record/test_sale_record_edge_cases.py::TestSaleRecordEdgeCases::test_search_variants_find_the_sale', 'Exact id no longer works either.'),
    'TC-SALE-SR-23': ("Re-test 2026-11-24 (Manik Pharma B-1): the exact id, lower case, padded, without SALE_ and with # all return 0 rows (GET sales/602?searchKey=... 200, empty); 'Walk-in Customer' returns 0; a registered customer's name works.", 'BUG-SALE-018', 'tests/sale/record/test_sale_record_edge_cases.py::TestSaleRecordEdgeCases::test_search_walk_in_customer', ''),
    'TC-SALE-SR-03': ("Re-test 2026-11-24 (Manik Pharma B-1): the exact id, lower case, padded, without SALE_ and with # all return 0 rows (GET sales/602?searchKey=... 200, empty); 'Walk-in Customer' returns 0; a registered customer's name works.", 'BUG-SALE-018', 'tests/sale/record/test_sale_record_views.py::TestSaleRecordViews::test_search_by_customer', ''),
})


ACTUAL.update({      # 2026-11-24: line discount rounding (CK-47) and the cart % label (BUG-SALE-084)
    'TC-SALE-CK-47': ('2026-11-24 (Manik Pharma B-1): 3.33 % of Tk 150 -> discount 5.00, line 145.00, Final 145, Round Off 0; 1.11 % of Tk 350 -> 3.89, 346.11, Final 346, Round Off -0.11; 0.99 % of Tk 50 -> 0.50, 49.50, Final 50, Round Off +0.50; the saved sale has the same figures.', '', 'tests/sale/checkout/test_checkout_edge_cases.py::TestCheckoutEdgeCases::test_line_discount_rounded_to_paisa', 'The line discount is rounded to the paisa, half up, before the totals.'),
    'TC-SALE-PC-29': ("2026-11-24 (Manik Pharma B-1): 3.33 % shows as '3%' on the cart line, 1.11 % and 0.99 % as '1%'; the amounts are right.", 'BUG-SALE-084', 'tests/sale/checkout/test_checkout_edge_cases.py::TestCheckoutEdgeCases::test_cart_shows_typed_discount_pct', ''),
})


ACTUAL.update({      # 2026-11-30: Sale Edit (answer 16) and negative sale (answer 17)
    'TC-SALE-SR-29': ('Pass (2026-11-30, Manik Pharma B-1: 2 -> 3 pcs, Tk 150; stock -1 more; the extra piece from the same batch)', '', 'tests/sale/record/test_sale_edit_flows.py::TestSaleEditCashierOff::test_quantity_up_takes_more_stock', 'Answers 16/17, 2026-11-30.'),
    'TC-SALE-SR-30': ('Pass (2026-11-30, Manik Pharma B-1: stock + 50 pcs refused, the sale stays 1 pc / Tk 50)', '', 'tests/sale/record/test_sale_edit_flows.py::TestSaleEditCashierOff::test_quantity_above_stock_refused', 'Answers 16/17, 2026-11-30.'),
    'TC-SALE-SR-31': ('Pass (2026-11-30, Manik Pharma B-1: price 60 -> bill 120, price 40 -> bill 80; profit moved by 2 x the difference)', '', 'tests/sale/record/test_sale_edit_flows.py::TestSaleEditCashierOff::test_price_change', 'Answers 16/17, 2026-11-30.'),
    'TC-SALE-SR-32': ('Pass (2026-11-30, Manik Pharma B-1: 3-C added in Edit Sale; two lines, Final Tk 500)', '', 'tests/sale/record/test_sale_edit_flows.py::TestSaleEditCashierOff::test_add_product', 'Answers 16/17, 2026-11-30.'),
    'TC-SALE-SR-33': ('Pass (2026-11-30, Manik Pharma B-1: 3-C removed with the bin icon; one line, Final Tk 100)', '', 'tests/sale/record/test_sale_edit_flows.py::TestSaleEditCashierOff::test_remove_line', 'Answers 16/17, 2026-11-30.'),
    'TC-SALE-SR-34': ('Pass (2026-11-30, Manik Pharma B-1: line 10 % -> 90; general 10 % -> 90; 1.11 % on 7 pcs -> 346, Round Off -0.11; line discount removed -> 100)', '', 'tests/sale/record/test_sale_edit_flows.py::TestSaleEditCashierOff::test_discount_edits', 'Answers 16/17, 2026-11-30.'),
    'TC-SALE-SR-35': ('**Fail** BUG-SALE-008 (2026-11-30, Manik Pharma B-1: a) paid 100 -> 60 Due 40 on sale and customer - Pass; b) paid 150 -> customer Advance 50 - Pass; c) Cash -> Card 2 % saved as CARD, commission 2 % of the card amount (Tk 102 -> 2.04, CK-17 rule) - Pass; d) Due sale paid in full -> Paid, customer Due 0 - Pass; e) walk-in 2 -> 1 pc, paid 100 kept, Profit & Sale -> status ADVANCE, not OVERPAID - Fail)', 'BUG-SALE-008', 'tests/sale/record/test_sale_edit_flows.py::TestSaleEditCashierOff::test_paid_less_leaves_due, test_paid_more_gives_advance, test_cash_to_card, test_due_sale_paid_in_full, test_walk_in_edited_below_paid', 'Answers 16/17, 2026-11-30.'),
    'TC-SALE-SR-36': ('Pass (2026-11-30, Manik Pharma B-1: walk-in -> registered paid 60 -> Due 40 on that customer; registered Due sale -> Walk in Customer paid 100 -> the Due left the old customer)', '', 'tests/sale/record/test_sale_edit_flows.py::TestSaleEditCashierOff::test_walk_in_to_registered, test_registered_to_walk_in', 'Answers 16/17, 2026-11-30.'),
    'TC-SALE-SR-37': ('**Fail** BUG-SALE-004 (2026-11-30, Manik Pharma B-1: a) Sale Record tiles follow the edit (-50 sales, -50 collected, -1 pc profit) but Dashboard Sales Tk 3,992 vs Sale Record Tk 4,092; b) ledger Closing Balance Tk 10 Dr after 2 -> 1 pc - Pass; c) loyalty - Blocked: no loyalty member can be created here (no SMS credit for the OTP), as for LY-01)', 'BUG-SALE-004', 'tests/sale/record/test_sale_edit_flows.py::TestSaleEditCashierOff::test_tiles_and_dashboard_follow_the_edit, test_ledger_follows_the_edit, test_loyalty_points_follow_the_edit', 'Answers 16/17, 2026-11-30.'),
    'TC-SALE-SR-38': ('Pass (2026-11-30, Manik Pharma B-1: Total Changes 2; entries 150 -> 100 and 100 -> 50, each opened with the blue arrow, one at a time)', '', 'tests/sale/record/test_sale_edit_flows.py::TestSaleEditCashierOff::test_edited_twice', 'Answers 16/17, 2026-11-30.'),
    'TC-SALE-SR-39': ('**Fail** BUG-SALE-088 (2026-11-30, Manik Pharma B-1: history lists Status, Customer Info, Total / Final Price, Paid Amount, Due Amount, Settlement Type, Approximate Profit, Product (Qty, Total), Payment; the unit price 50 -> 60 and the 10 % line discount are not recorded)', 'BUG-SALE-088', 'tests/sale/record/test_sale_edit_flows.py::TestSaleEditCashierOff::test_history_lists_every_field', 'Answers 16/17, 2026-11-30.'),
    'TC-SALE-SR-40': ('Pass (2026-11-30, Manik Pharma B-2, Cashier ON: qty 4, line discount 50 %, 3-C added and removed; saved as TEST PRODUCT 4 pcs, Tk 100)', '', 'tests/sale/record/test_sale_edit_cashier_mode.py::TestSaleEditCashierOn::test_edit_items_allowed', 'Answers 16/17, 2026-11-30.'),
    'TC-SALE-SR-41': ('**Fail** BUG-SALE-085 (2026-11-30, Manik Pharma B-2, Cashier ON: the Customer Paid box (100) is editable in Edit Sale Checkout)', 'BUG-SALE-085', 'tests/sale/record/test_sale_edit_cashier_mode.py::TestSaleEditCashierOn::test_paid_box_locked', 'Answers 16/17, 2026-11-30.'),
    'TC-SALE-SR-42': ("Pass (2026-11-30, Manik Pharma B-2, Cashier ON: 'Customer Paid' Tk 100 shown with CASH, and with CARD for a card sale)", '', 'tests/sale/record/test_sale_edit_cashier_mode.py::TestSaleEditCashierOn::test_customer_paid_and_method_shown', 'Answers 16/17, 2026-11-30.'),
    'TC-SALE-SR-43': ("**Fail** BUG-SALE-086 (2026-11-30, Manik Pharma B-2, Cashier ON: 2 -> 3 pcs, Update Sale opens a dialog with only 'Less & Sale / Discount'; the edit cannot be saved with the paid amount kept and the rest left for the cashier)", 'BUG-SALE-086', 'tests/sale/record/test_sale_edit_cashier_mode.py::TestSaleEditCashierOn::test_paid_amount_kept', 'Answers 16/17, 2026-11-30.'),
    'TC-SALE-SR-44': ('**Fail** BUG-SALE-086 (2026-11-30, Manik Pharma B-2, Cashier ON: same dialog; the edited sale never reaches the Cashier screen (Waiting in Queue 0))', 'BUG-SALE-086', 'tests/sale/record/test_sale_edit_cashier_mode.py::TestSaleEditCashierOn::test_cashier_collects_after_edit', 'Answers 16/17, 2026-11-30.'),
    'TC-SALE-IV-15': ('Pass (2026-11-30, Manik Pharma B-2: new product, 3 pcs at Tk 20 with no stock -> cost Pending, profit 0; Pending accepted until stock arrives, answer 17)', '', 'tests/sale/stock/test_negative_sale_profit.py::TestNegativeSale::test_first_profit_uses_default_cost', 'Answers 16/17, 2026-11-30.'),
    'TC-SALE-IV-16': ('Pass (2026-11-30, Manik Pharma B-2: after 1 box at Tk 12 a pc is bought: stock 7, Pending cleared, profit 24, Sale Record Profit tile followed)', '', 'tests/sale/stock/test_negative_sale_profit.py::TestNegativeSale::test_inventory_adjusts_the_sale', 'Answers 16/17, 2026-11-30.'),
    'TC-SALE-IV-17': ('Pass (2026-11-30, Manik Pharma B-2: price, paid, due, status, customer, items and payments unchanged; only the profit changed)', '', 'tests/sale/stock/test_negative_sale_profit.py::TestNegativeSale::test_only_profit_changes', 'Answers 16/17, 2026-11-30.'),
    'TC-SALE-IV-18': ('**Fail** BUG-SALE-087 (2026-11-30, Manik Pharma B-2: FIFO right - older sale 6 pcs at Tk 12, profit 48; newer 4 pcs at Tk 12 + 2 pcs Pending; but the stock shows 0 instead of -2)', 'BUG-SALE-087', 'tests/sale/stock/test_negative_sale_profit.py::TestNegativeSale::test_fifo_oldest_first_and_partial', 'Answers 16/17, 2026-11-30.'),
    'TC-SALE-IV-19': ('**Fail** BUG-SALE-087 (2026-11-30, Manik Pharma B-2: the newer sale gets 4 pcs at Tk 12 and 2 pcs stay Pending - right; the 2 owed pieces are missing from the stock (0, not -2))', 'BUG-SALE-087', 'tests/sale/stock/test_negative_sale_profit.py::TestNegativeSale::test_fifo_oldest_first_and_partial', 'Answers 16/17, 2026-11-30.'),
    'TC-SALE-IV-20': ('Pass (2026-11-30, Manik Pharma B-2: 1 box at Tk 200 sold with no stock (Pending), then 1 box Tk 120 + 10 free bought -> re-costed at Tk 6 a pc, profit 140)', '', 'tests/sale/stock/test_negative_sale_profit.py::TestNegativeSale::test_box_sale_and_free_pieces', 'Answers 16/17, 2026-11-30.'),
    'TC-SALE-IV-21': ("Pass (2026-11-30, Manik Pharma B-2: the Profit tile moved by the sale's profit change after the inventory)", '', 'tests/sale/stock/test_negative_sale_profit.py::TestNegativeSale::test_inventory_adjusts_the_sale', 'Answers 16/17, 2026-11-30.'),
    'TC-SALE-IV-22': ("Pass (2026-11-30, Manik Pharma B-2: Due sale of 3 pcs (paid 30, Due 30): after the inventory the sale's Due and the customer's balance stay 30)", '', 'tests/sale/stock/test_negative_sale_profit.py::TestNegativeSale::test_customer_due_untouched', 'Answers 16/17, 2026-11-30.'),
    'TC-SALE-IV-23': ('Pass (2026-11-30, Manik Pharma B-2: 3 pcs sold, 1 returned -> stock -2; 1 box bought -> stock 8)', '', 'tests/sale/stock/test_negative_sale_profit.py::TestNegativeSale::test_return_before_arrival', 'Answers 16/17, 2026-11-30.'),
    'TC-SALE-IV-24': ('Pass (2026-11-30, Manik Pharma B-2: 3 pcs sold, edited to 2 pcs -> after 1 box: stock 8, profit 16)', '', 'tests/sale/stock/test_negative_sale_profit.py::TestNegativeSale::test_edit_before_arrival', 'Answers 16/17, 2026-11-30.'),
    'TC-SALE-SC-37': ('**Fail** BUG-SALE-023 (2026-11-30, Manik Pharma B-2, Allow Loss Sale OFF: a POS cart line edited to a 100 % discount (Save Changes) is sold - sale created, profit -1.80)', 'BUG-SALE-023', 'tests/sale/record/test_sale_edit_cashier_mode.py::TestEditBelowCost::test_pos_line_edit_below_cost', 'Answers 16/17, 2026-11-30.'),
    'TC-SALE-SC-41': ('**Fail** BUG-SALE-023 (2026-11-30, Manik Pharma B-2, Allow Loss Sale OFF, Cashier ON: Cashier > Edit Items, line discount 100 % -> PUT sales/update 200, the queued sale updated to profit -1.80)', 'BUG-SALE-023', 'tests/sale/record/test_sale_edit_cashier_mode.py::TestEditBelowCost::test_cashier_edit_items_below_cost', 'Answers 16/17, 2026-11-30.'),
    'TC-SALE-IV-06': ('Pass (2026-11-30, Manik Pharma B-2: cost Pending until stock arrives - accepted (answer 17); the next inventory re-costs the sale (IV-16); BUG-SALE-041 closed)', '', 'tests/sale/stock/test_negative_sale_profit.py::TestNegativeSale::test_first_profit_uses_default_cost', 'Answers 16/17, 2026-11-30.'),
})


ACTUAL.update({      # 2026-12-01: product stock vs Product Life Cycle (BUG-SALE-087)
    'TC-SALE-IV-25': ("2026-12-01 (Manik Pharma B-1 replay): product stock / life-cycle net: -5/-5, -10/-10, buy 8 -> 0/-2, buy 5 -> 3/3, -2/-2, buy 1 -> 0/-1, -2/-3, edit 2 -> 3 -> -3/-4. Tester: Pharmacy Y '100% 1 LITER JUICE' My Products -3, Life Cycle -4.", 'BUG-SALE-087', 'scratchpad replay (manual script)', 'Same root cause as IV-18.'),
})


ACTUAL.update({      # 2026-12-01: remaining Sale Edit cases SR-45..SR-65
    'TC-SALE-SR-45': ("Pass (2026-12-01, Manik Pharma B-2: saved, payment CASH 150 kept; the walk-in's extra Tk 50 left the sale as status ADVANCE, settlement PROFIT - see BUG-SALE-008 (answer 11: Overpaid); refund / keep rule for Cashier Mode still to confirm)", 'BUG-SALE-008', 'tests/sale/record/test_sale_edit_more.py::TestEditCashierModeMore::test_lower_bill_keeps_payment', 'Sale Edit, 2026-12-01.'),
    'TC-SALE-SR-46': ("Pass - observed (2026-12-01, Manik Pharma B-2: Edit Sale is offered for a waiting sale; raising its bill offers only 'Less & Sale / Discount', so the edit cannot be saved without a discount - BUG-SALE-086; editability rule to confirm)", 'BUG-SALE-086', 'tests/sale/record/test_sale_edit_more.py::TestEditCashierModeMore::test_edit_while_waiting_in_queue', 'Sale Edit, 2026-12-01.'),
    'TC-SALE-SR-47': ('Pass (2026-12-01, Manik Pharma B-2: CASH 60 + CARD 40 and MFS 100 shown with Customer Paid)', '', 'tests/sale/record/test_sale_edit_more.py::TestEditCashierModeMore::test_split_and_mfs_shown', 'Sale Edit, 2026-12-01.'),
    'TC-SALE-SR-48': ("**Fail** BUG-SALE-085, BUG-SALE-066 (2026-12-01, Manik Pharma B-2, staff Rahmana Begum: /cashier opens ('Waiting in Queue 0'); the Customer Paid box is editable in Edit Sale Checkout)", 'BUG-SALE-085', 'tests/user_management/permissions/test_sale_screens_by_role.py::TestSaleScreensByRole::test_editor_without_cashier_cannot_change_paid', 'Sale Edit, 2026-12-01.'),
    'TC-SALE-SR-49': ('Pass (2026-12-01, Manik Pharma B-2: history entry shows the payment as BANK)', '', 'tests/sale/record/test_sale_edit_more.py::TestEditCashierModeMore::test_history_records_cashier_change', 'Sale Edit, 2026-12-01.'),
    'TC-SALE-SR-50': ('**Fail** BUG-SALE-089 (2026-12-01, Manik Pharma B-1: two PUT sales/update/1055/602 requests sent)', 'BUG-SALE-089', 'tests/sale/record/test_sale_edit_more.py::TestEditMore::test_double_click_update', 'Sale Edit, 2026-12-01.'),
    'TC-SALE-SR-51': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_more.py::TestEditMore::test_leave_without_update', 'Sale Edit, 2026-12-01.'),
    'TC-SALE-SR-52': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_more.py::TestEditMore::test_cancelled_sale_not_editable', 'Sale Edit, 2026-12-01.'),
    'TC-SALE-SR-53': ('**Fail** BUG-SALE-090 (2026-12-01, Manik Pharma B-1: PUT sales/update 200; the sale keeps TEST PRODUCT 2 pcs and Total Tk 100 but Final Price Tk 0, Paid Tk 0 (was 100), profit -3.60, status UPDATED)', 'BUG-SALE-090', 'tests/sale/record/test_sale_edit_more.py::TestEditMore::test_remove_every_line_refused', 'Sale Edit, 2026-12-01.'),
    'TC-SALE-SR-54': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_more.py::TestEditMore::test_quantity_down_back_to_batch', 'Sale Edit, 2026-12-01.'),
    'TC-SALE-SR-55': ('Pass (2026-12-01, Manik Pharma B-1: stock -3)', '', 'tests/sale/record/test_sale_edit_more.py::TestEditMore::test_edit_above_stock_oos_on', 'Sale Edit, 2026-12-01.'),
    'TC-SALE-SR-56': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_more.py::TestEditMore::test_edit_below_cost_loss_on', 'Sale Edit, 2026-12-01.'),
    'TC-SALE-SR-57': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_more.py::TestEditMore::test_unit_pc_to_box', 'Sale Edit, 2026-12-01.'),
    'TC-SALE-SR-58': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_more.py::TestEditMore::test_mode_kept_after_global_change', 'Sale Edit, 2026-12-01.'),
    'TC-SALE-SR-59': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_more.py::TestEditMore::test_product_price_change_after_sale', 'Sale Edit, 2026-12-01.'),
    'TC-SALE-SR-60': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_more.py::TestEditMore::test_card_commission_recalculated', 'Sale Edit, 2026-12-01.'),
    'TC-SALE-SR-61': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_more.py::TestEditMore::test_default_customer_discount_on_switch', 'Sale Edit, 2026-12-01.'),
    'TC-SALE-SR-62': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_more.py::TestEditMore::test_details_after_edit', 'Sale Edit, 2026-12-01.'),
    'TC-SALE-SR-63': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_more.py::TestEditMore::test_lowered_below_paid_gives_advance', 'Sale Edit, 2026-12-01.'),
    'TC-SALE-SR-64': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_more.py::TestEditMore::test_two_editors_at_once', 'Sale Edit, 2026-12-01.'),
    'TC-SALE-SR-65': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_more.py::TestEditMore::test_cash_closer_follows_paid_change', 'Sale Edit, 2026-12-01.'),
    'TC-SALE-SR-66': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_history.py::TestHistoryEntry::test_never_edited_sale_has_no_history', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-67': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_history.py::TestHistoryEntry::test_entry_who_and_when', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-68': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_history.py::TestHistoryEntry::test_drawer_matches_api', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-69': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_history.py::TestHistoryEntry::test_only_changed_fields_listed', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-70': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_history.py::TestHistoryEntry::test_quantity_change_recorded', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-71': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_history.py::TestHistoryEntry::test_added_product_recorded', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-72': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_history.py::TestHistoryEntry::test_removed_product_recorded', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-73': ('Fail BUG-SALE-088 (only Product 1 Total 100 -> 120) (2026-12-01, Manik Pharma B-1)', 'BUG-SALE-088', 'tests/sale/record/test_sale_edit_history.py::TestHistoryEntry::test_unit_price_recorded', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-74': ('Fail BUG-SALE-088 (only Product 1 Total 100 -> 90) (2026-12-01, Manik Pharma B-1)', 'BUG-SALE-088', 'tests/sale/record/test_sale_edit_history.py::TestHistoryEntry::test_line_discount_recorded', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-75': ("Fail BUG-SALE-092 (10 %: Pass; Tk 5: '0%' -> '5.00') (2026-12-01, Manik Pharma B-1)", 'BUG-SALE-092', 'tests/sale/record/test_sale_edit_history.py::TestHistoryEntry::test_general_discount_recorded', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-76': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_history.py::TestHistoryEntry::test_payment_method_change_recorded', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-77': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_history.py::TestHistoryEntry::test_split_payment_recorded', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-78': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_history.py::TestHistoryEntry::test_unit_change_recorded', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-79': ('Pass (both directions) (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_history.py::TestHistoryEntry::test_customer_change_recorded', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-80': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_history.py::TestHistoryEntry::test_paid_change_recorded', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-81': ('Blocked (a loyalty member needs an SMS OTP, as LY-01) (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_history.py::TestHistoryEntry::test_loyalty_points_recorded', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-82': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_history.py::TestNoEntry::test_refused_update_adds_no_entry', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-83': ('Fail BUG-SALE-090 (the empty sale is saved and logged: Netting Amount, Final / Paid -> 0, Settlement LESS) (2026-12-01, Manik Pharma B-1)', 'BUG-SALE-090', 'tests/sale/record/test_sale_edit_history.py::TestNoEntry::test_remove_every_line_adds_no_entry', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-84': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_history.py::TestNoEntry::test_leave_without_update_adds_no_entry', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-85': ('Fail BUG-SALE-093 (entry with Status ACTIVE -> UPDATED only) (2026-12-01, Manik Pharma B-1)', 'BUG-SALE-093', 'tests/sale/record/test_sale_edit_history.py::TestNoEntry::test_update_without_changes', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-86': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_history.py::TestHistoryLifecycle::test_history_after_cancel', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-87': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_history.py::TestHistoryLifecycle::test_history_after_return', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-88': ("Fail - rule to confirm OBS-SALE-030 (the sale's history stays empty after Pay Due) (2026-12-01, Manik Pharma B-1)", '', 'tests/sale/record/test_sale_edit_history.py::TestHistoryLifecycle::test_pay_due_recorded', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-89': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_history.py::TestHistoryLifecycle::test_three_edits_order_and_chain', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-90': ('Fail BUG-SALE-096 (20 of 21 listed) (2026-12-01, Manik Pharma B-1)', 'BUG-SALE-096', 'tests/sale/record/test_sale_edit_history.py::TestHistoryLifecycle::test_more_than_twenty_edits', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-91': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_history.py::TestHistoryLifecycle::test_history_belongs_to_its_sale', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-92': ('Fail BUG-SALE-091 (another day still lists the entry; the API ignores changeDate) (2026-12-01, Manik Pharma B-1)', 'BUG-SALE-091', 'tests/sale/record/test_sale_edit_history.py::TestHistoryDateSearch::test_date_search_filters', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-93': ('Fail BUG-SALE-094 (2026-12-01, Manik Pharma B-1)', 'BUG-SALE-094', 'tests/sale/record/test_sale_edit_history.py::TestHistoryDateSearch::test_future_dates_not_selectable', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-94': ('Fail BUG-SALE-095 (size -1 and page -1 give 500; the rest as expected) (2026-12-01, Manik Pharma B-1)', 'BUG-SALE-095', 'tests/sale/record/test_sale_edit_history.py::TestHistoryApi::test_history_api_bad_requests', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-95': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_history.py::TestHistoryCashierMode::test_plain_approval_is_not_an_edit', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-96': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_history.py::TestHistoryCashierMode::test_edit_in_queue_recorded', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-17': ('Pass (2026-12-01, Manik Pharma B-1: no edit/delete control; PUT/POST/PATCH/DELETE on sales/history answer 405, history unchanged)', '', 'tests/sale/record/test_sale_record_actions.py::TestSaleRecordActions::test_edit_history_is_read_only; tests/sale/record/test_sale_edit_history.py::TestHistoryApi::test_history_api_is_read_only', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-NF-04': ('Pass (2026-12-01, Manik Pharma B-1: changedBy = signed-in Owner, changedAt within the edit, Field / From / To rows)', '', 'tests/sale/record/test_sale_record_actions.py::TestSaleRecordActions::test_audit_trail_after_edit', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-97': ('Fail BUG-SALE-106 (2026-12-02, Manik Pharma B-1, staff John Doe QA_STAFF_LABEL=b1: with Sale Record VIEW 200 - as expected; WITHOUT Sale Record the real sale SALE_20261202_03 answers 200 with its history and an unknown sale 404, not 403)', 'BUG-SALE-106', 'tests/user_management/permissions/test_sale_screens_by_role.py::TestSaleScreensByRole::test_history_api_needs_record_view', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-98': ('Pass (2026-12-02, Manik Pharma B-1: the edit by staff John Doe is recorded as changedBy John Doe, not the Owner)', '', 'tests/user_management/permissions/test_sale_screens_by_role.py::TestSaleScreensByRole::test_staff_edit_recorded_under_staff_name', 'Sale Edit History, 2026-12-01.'),
    'TC-SALE-SR-99': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/stock/test_edit_reconciliation.py::TestAdvanceSaleReconciliation::test_advance_sale', 'Sale Edit coverage, 2026-12-01.'),
    'TC-SALE-SR-100': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/stock/test_edit_reconciliation.py::TestAdvanceSaleReconciliation::test_sale_paid_from_advance', 'Sale Edit coverage, 2026-12-01.'),
    'TC-SALE-SR-101': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/stock/test_edit_reconciliation.py::TestEditReconciliation::test_walk_in_edit_up', 'Sale Edit coverage, 2026-12-01.'),
    'TC-SALE-SR-102': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/stock/test_edit_reconciliation.py::TestEditReconciliation::test_due_sale_edit_down', 'Sale Edit coverage, 2026-12-01.'),
    'TC-SALE-SR-103': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/stock/test_edit_reconciliation.py::TestEditReconciliation::test_due_sale_edit_up', 'Sale Edit coverage, 2026-12-01.'),
    'TC-SALE-SR-104': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/stock/test_edit_reconciliation.py::TestEditReconciliation::test_advance_sale_edit_up', 'Sale Edit coverage, 2026-12-01.'),
    'TC-SALE-SR-105': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/stock/test_edit_reconciliation.py::TestEditReconciliation::test_advance_sale_edit_down', 'Sale Edit coverage, 2026-12-01.'),
    'TC-SALE-SR-106': ('Pass (2026-12-02, Manik Pharma B-1: A 60 -> 0, B 0 -> 60, Customer Due and Treasury unchanged)', '', 'tests/sale/stock/test_edit_reconciliation.py::TestEditReconciliation::test_due_moved_to_other_customer', 'Sale Edit coverage, 2026-12-01.'),
    'TC-SALE-SR-107': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/stock/test_edit_reconciliation.py::TestEditReconciliation::test_walk_in_to_customer_paid_less', 'Sale Edit coverage, 2026-12-01.'),
    'TC-SALE-SR-108': ('Pass (CARD, BANK, MFS) (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/stock/test_edit_reconciliation.py::TestEditReconciliation::test_method_change_moves_accounts', 'Sale Edit coverage, 2026-12-01.'),
    'TC-SALE-SR-109': ('Fail BUG-SALE-102 (box shows 40; the booking itself is correct) (2026-12-01, Manik Pharma B-1)', 'BUG-SALE-102', 'tests/sale/stock/test_edit_reconciliation.py::TestEditReconciliation::test_edit_after_pay_due_paid_untouched', 'Sale Edit coverage, 2026-12-01.'),
    'TC-SALE-SR-109b': ('Fail BUG-SALE-102 (payments 70 + 30; Treasury and Cash Closer +30; Advance 50) (2026-12-01, Manik Pharma B-1)', 'BUG-SALE-102', 'tests/sale/stock/test_edit_reconciliation.py::TestEditReconciliation::test_edit_after_pay_due', 'Sale Edit coverage, 2026-12-01.'),
    'TC-SALE-SR-110': ("Pass (refused: 'Return documents cannot be edited') (2026-12-01, Manik Pharma B-1)", '', 'tests/sale/record/test_sale_edit_gaps.py::TestEditAfterReturn::test_edit_below_returned_refused', 'Sale Edit coverage, 2026-12-01.'),
    'TC-SALE-SR-111': ('Fail BUG-SALE-105 (offered, refused at Update Sale) (2026-12-01, Manik Pharma B-1)', 'BUG-SALE-105', 'tests/sale/record/test_sale_edit_gaps.py::TestEditAfterReturn::test_edit_up_after_return', 'Sale Edit coverage, 2026-12-01.'),
    'TC-SALE-SR-112': ("Inconclusive (GET refused; PUT with an empty body answers 400 'Sale must contain at least one item' - validation runs before any pharmacy check, so the check could not be shown; the 598 sale was unchanged. A conclusive test needs a valid body and would modify a real sale: awaiting approval / developer review) (2026-12-01, Manik Pharma B-1)", '', 'tests/sale/record/test_sale_edit_gaps.py::TestOtherPharmacySale::test_other_pharmacy_sale_api', 'Sale Edit coverage, 2026-12-01.'),
    'TC-SALE-SR-113': ('Pass (2026-12-02, Manik Pharma B-1: the lines of the 598 sale are not loaded)', '', 'tests/sale/record/test_sale_edit_gaps.py::TestOtherPharmacySale::test_other_pharmacy_sale_edit_screen', 'Sale Edit coverage, 2026-12-01.'),
    'TC-SALE-SR-114': ('Fail BUG-SALE-103 (qty 0.5 saved; the other six refused) (2026-12-01, Manik Pharma B-1)', 'BUG-SALE-103', 'tests/sale/record/test_sale_edit_gaps.py::TestEditValidation::test_invalid_line_values_refused', 'Sale Edit coverage, 2026-12-01.'),
    'TC-SALE-SR-115': ('Not automated (the receipt PDF keeps its text as glyph codes: check by eye) (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_gaps.py::TestReceiptAfterEdit::test_receipt_shows_edited_sale', 'Sale Edit coverage, 2026-12-01.'),
    'TC-SALE-SR-116': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_gaps.py::TestEditBatches::test_edit_spills_into_next_batch', 'Sale Edit coverage, 2026-12-01.'),
    'TC-SALE-SR-117': ('Pass (2026-12-02, Manik Pharma B-1: the extra piece is not taken from the expired batch; with the active batch empty it is sold without a batch, cost pending, as Out of Stock Sale is ON)', '', 'tests/sale/record/test_sale_edit_gaps.py::TestEditBatches::test_edit_skips_expired_batch', 'Sale Edit coverage, 2026-12-01.'),
    'TC-SALE-SR-118': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_gaps.py::TestEditWholesale::test_wholesale_sale_edit', 'Sale Edit coverage, 2026-12-01.'),
    'TC-SALE-SR-119': ('Pass (saved; Due 10 on sale and customer; the inactive state after the switch was not re-read) (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_gaps.py::TestEditDeactivatedCustomer::test_edit_sale_of_deactivated_customer', 'Sale Edit coverage, 2026-12-01.'),
    'TC-SALE-SR-120': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_gaps.py::TestEditOlderSale::test_edit_keeps_sale_date', 'Sale Edit coverage, 2026-12-01.'),
    'TC-SALE-SR-121': ('Pass (2026-12-02, Manik Pharma B-1: editable, keeps its date, not moved to today, logged; put back afterwards - the restore is not asserted)', '', 'tests/sale/record/test_sale_edit_gaps.py::TestEditOlderSale::test_older_sale_keeps_its_day', 'Sale Edit coverage, 2026-12-01.'),
    'TC-SALE-SR-122': ('Pass (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_gaps.py::TestFailedUpdate::test_server_error_on_update', 'Sale Edit coverage, 2026-12-01.'),
    'TC-SALE-SR-123': ('Not run (needs QA_BULK_PRODUCTS: 10+ stocked products) (2026-12-01, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_gaps.py::TestLargeSale::test_large_sale_edit', 'Sale Edit coverage, 2026-12-01.'),
    'TC-SALE-SR-124': ('Fail BUG-SALE-104 (4 selects with no name, 5 inputs named only by placeholder) (2026-12-01, Manik Pharma B-1)', 'BUG-SALE-104', 'tests/sale/record/test_sale_edit_gaps.py::TestEditAccessibility::test_edit_screens_have_accessible_names', 'Sale Edit coverage, 2026-12-01.'),
    'TC-SALE-SR-125': ('Fail BUG-SALE-107 (price 10^12 saved) and BUG-SALE-103 (qty 0.5 saved); other 6 refused; saved sales cancelled (2026-12-02, Manik Pharma B-1)', 'BUG-SALE-107, BUG-SALE-103', 'tests/sale/record/test_sale_edit_risks.py::TestServerChecks::test_tampered_update_refused', 'Sale Edit damage scenarios, 2026-12-02.'),
    'TC-SALE-SR-126': ('Pass (200; server recalculated Final Price Tk 150) (2026-12-02, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_risks.py::TestServerChecks::test_client_total_not_trusted', 'Sale Edit damage scenarios, 2026-12-02.'),
    'TC-SALE-SR-127': ('Pass (404 Customer not found; sale unchanged) (2026-12-02, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_risks.py::TestServerChecks::test_other_pharmacy_customer_refused', 'Sale Edit damage scenarios, 2026-12-02.'),
    'TC-SALE-SR-128': ('Pass (200 but the foreign product id was ignored; line kept TEST PRODUCT) (2026-12-02, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_risks.py::TestServerChecks::test_other_pharmacy_product_refused', 'Sale Edit damage scenarios, 2026-12-02.'),
    'TC-SALE-SR-129': ('Pass (2026-12-02, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_risks.py::TestDrift::test_many_edits_no_drift', 'Sale Edit damage scenarios, 2026-12-02.'),
    'TC-SALE-SR-130': ('Pass (2026-12-02, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_risks.py::TestRefundAfterEdit::test_refund_uses_edited_price', 'Sale Edit damage scenarios, 2026-12-02.'),
    'TC-SALE-SR-131': ('Pass (edit saved; closed day entry unchanged) (2026-12-02, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_risks.py::TestClosedCashDay::test_edit_after_cash_day_closed', 'Sale Edit damage scenarios, 2026-12-02.'),
    'TC-SALE-SR-132': ('Pass (stale edit refused 400; Pay Due kept, Due 30) (2026-12-02, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_risks.py::TestRaces::test_edit_racing_pay_due', 'Sale Edit damage scenarios, 2026-12-02.'),
    'TC-SALE-SR-133': ('Pass (refused, sale intact; answer is a 500, see BUG-SALE-105) (2026-12-02, Manik Pharma B-1)', 'BUG-SALE-105', 'tests/sale/record/test_sale_edit_risks.py::TestRaces::test_edit_racing_return', 'Sale Edit damage scenarios, 2026-12-02.'),
    'TC-SALE-SR-134': ('Pass (2026-12-02, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_risks.py::TestEmptiedBatch::test_edit_down_into_emptied_batch', 'Sale Edit damage scenarios, 2026-12-02.'),
    'TC-SALE-SR-135': ('Pass (stored, never executed) (2026-12-02, Manik Pharma B-1)', '', 'tests/sale/record/test_sale_edit_risks.py::TestStoredScript::test_script_in_edit_text_fields', 'Sale Edit damage scenarios, 2026-12-02.'),
    'TC-SALE-SR-136': ('Fail BUG-SALE-107 (both saved without warning; cancelled) (2026-12-02, Manik Pharma B-1)', 'BUG-SALE-107', 'tests/sale/record/test_sale_edit_risks.py::TestScreenPriceLimit::test_pos_huge_price', 'Sale Edit damage scenarios, 2026-12-02.'),
    'TC-SALE-SR-137': ('Fail BUG-SALE-107 (both saved without warning; cancelled) (2026-12-02, Manik Pharma B-1)', 'BUG-SALE-107', 'tests/sale/record/test_sale_edit_risks.py::TestScreenPriceLimit::test_edit_huge_price', 'Sale Edit damage scenarios, 2026-12-02.'),
})


ACTUAL.update({      # 2026-12-07: Due collection DC-01..DC-41
    'TC-SALE-DC-01': ('Pass (2026-12-07, Manik Pharma B-1)', '', 'tests/sale/customer/test_due_collection.py::TestPayDueBalances::test_partial_pay_due', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-02': ('Pass (2026-12-07, Manik Pharma B-1)', '', 'tests/sale/customer/test_due_collection.py::TestPayDueBalances::test_full_pay_due', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-03': ('Pass (2026-12-07, Manik Pharma B-1)', '', 'tests/sale/customer/test_due_collection.py::TestPayDueBalances::test_overpay_becomes_advance', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-04': ('Pass (2026-12-07, Manik Pharma B-1)', '', 'tests/sale/customer/test_due_collection.py::TestPayDueBalances::test_deposit_without_due', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-05': ('Pass (2026-12-07, Manik Pharma B-1)', '', 'tests/sale/customer/test_due_collection.py::TestAllocation::test_oldest_sale_first', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-06': ('Fail BUG-SALE-112 (the older sale was paid, not the clicked one)', 'BUG-SALE-112', 'tests/sale/customer/test_due_collection.py::TestAllocation::test_pay_due_pays_the_clicked_sale', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-07': ('Pass (2026-12-07, Manik Pharma B-1)', '', 'tests/sale/customer/test_due_collection.py::TestAllocation::test_opening_balance_and_sales_add_up', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-08': ('Pass (2026-12-07, Manik Pharma B-1)', '', 'tests/sale/customer/test_due_collection.py::TestPaymentAccounts::test_pay_due_by_method', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-09': ('Pass (2026-12-07, Manik Pharma B-1)', '', 'tests/sale/customer/test_due_collection.py::TestCancelPayment::test_cancel_payment_reverses_everything', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-10': ('Pass (2026-12-07, Manik Pharma B-1)', '', 'tests/sale/customer/test_due_collection.py::TestCancelPayment::test_cancel_sale_after_due_collected', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-11': ('Pass (2026-12-07, Manik Pharma B-1)', '', 'tests/sale/customer/test_due_collection.py::TestPaymentTypes::test_return_type_refunds_advance', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-12': ('Fail BUG-SALE-111 (both accepted: Due 50 -> 70 and Advance 30 -> Due 20)', 'BUG-SALE-111', 'tests/sale/customer/test_due_collection.py::TestPaymentTypes::test_return_type_needs_an_advance', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-13': ('Fail BUG-SALE-109 (customer 0, sale Due still 60)', 'BUG-SALE-109', 'tests/sale/customer/test_due_collection.py::TestPaymentTypes::test_bad_debts_write_off', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-14': ('Fail BUG-SALE-113 (Tk 10^12 accepted, then cancelled; letters and decimals handled)', 'BUG-SALE-113', 'tests/sale/customer/test_due_collection.py::TestPaymentValidation::test_amount_box', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-15': ('Pass (2026-12-07, Manik Pharma B-1)', '', 'tests/sale/customer/test_due_collection.py::TestPaymentValidation::test_method_required', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-16': ('Pass (2026-12-07, Manik Pharma B-1)', '', 'tests/sale/customer/test_due_collection.py::TestPaymentValidation::test_payment_for_deactivated_customer', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-17': ('Fail BUG-SALE-110 (due today is put in Overdue; Upcoming and Overdue correct)', 'BUG-SALE-110', 'tests/sale/customer/test_due_collection.py::TestDueCollectScreen::test_due_date_tabs', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-18': ('Pass (2026-12-07, Manik Pharma B-1)', '', 'tests/sale/customer/test_due_collection.py::TestDueCollectScreen::test_due_totals_agree', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-19': ('Pass (2026-12-07, Manik Pharma B-1)', '', 'tests/sale/customer/test_due_collection.py::TestDueCollectScreen::test_paid_tab_and_search', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-20': ('Blocked (needs a customer on the Today tab, which stays empty)', 'BUG-SALE-110', 'tests/sale/customer/test_due_collection.py::TestDueCollectScreen::test_collect_from_due_collect_row', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-21': ('Fail BUG-SALE-113 (Tk 10^12 accepted, then cancelled; customer id in the body is ignored and the path customer is paid - observation; the other six are refused)', 'BUG-SALE-113', 'tests/sale/customer/test_due_collection.py::TestPaymentServerChecks::test_tampered_payment_refused', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-22': ('Pass (2026-12-07, Manik Pharma B-1)', '', 'tests/sale/customer/test_due_collection.py::TestPaymentServerChecks::test_two_tabs_collect_the_same_due', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-23': ('Pass (2026-12-07, Manik Pharma B-1)', '', 'tests/sale/customer/test_due_collection.py::TestPaymentServerChecks::test_script_in_payment_note', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-24': ('Not run (no QA customer had a Due from an earlier, closed day)', '', 'tests/sale/customer/test_due_collection.py::TestPaymentCashDay::test_old_due_collected_today', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-25': ('Pass (2026-12-07, Manik Pharma B-1: CREATE reaches the API; the VIEW-only amount-0 probe got validation 400, so DC-25b settles it: a real payment gets 403)', '', 'tests/user_management/permissions/test_sale_screens_by_role.py::TestSaleScreensByRole::test_payment_api_needs_customer_payment', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-25b': ('Pass (2026-12-07, Manik Pharma B-1)', '', 'tests/user_management/permissions/test_sale_screens_by_role.py::TestSaleScreensByRole::test_view_only_cannot_record_payment', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-26': ('Pass (2026-12-07, Manik Pharma B-1)', '', 'tests/sale/customer/test_due_collection_more.py::TestCancelPaths::test_cancel_from_payment_history', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-27': ('Pass (2026-12-07, Manik Pharma B-1)', '', 'tests/sale/customer/test_due_collection_more.py::TestCancelPaths::test_cancel_bad_debts_and_return', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-28': ('Pass (2026-12-07, Manik Pharma B-1)', '', 'tests/sale/customer/test_due_collection_more.py::TestCancelPaths::test_cancel_request_replayed', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-29': ('Pass (2026-12-07, Manik Pharma B-1)', '', 'tests/sale/customer/test_due_collection_more.py::TestCancelAfterSaleChanged::test_cancel_after_return', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-30': ('Pass (2026-12-07, Manik Pharma B-1)', '', 'tests/sale/customer/test_due_collection_more.py::TestCancelAfterSaleChanged::test_cancel_after_edit', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-31': ('Pass (2026-12-07, Manik Pharma B-1)', '', 'tests/sale/customer/test_due_collection_more.py::TestCancelAfterSaleChanged::test_return_of_sale_paid_by_due_collection', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-32': ('Pass (2026-12-07, Manik Pharma B-1)', '', 'tests/sale/customer/test_due_collection_more.py::TestAllocationEdges::test_three_sales', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-33': ('Pass (2026-12-07, Manik Pharma B-1)', '', 'tests/sale/customer/test_due_collection_more.py::TestAllocationEdges::test_paisa_dues', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-34': ('Fail BUG-SALE-109 (customer 30, sale Dues still 60 and 50)', 'BUG-SALE-109', 'tests/sale/customer/test_due_collection_more.py::TestAllocationEdges::test_bad_debts_across_sales', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-35': ('Pass (2026-12-07, Manik Pharma B-1)', '', 'tests/sale/customer/test_due_collection_more.py::TestCashierMode::test_payment_with_separate_cashier', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-36': ('Pass (2026-12-07, Manik Pharma B-1)', '', 'tests/sale/customer/test_due_collection_more.py::TestDueCollectFilters::test_due_date_filter_reset_and_paging', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-37': ('Pass (2026-12-07, Manik Pharma B-1)', '', 'tests/sale/customer/test_due_collection_more.py::TestDueCollectFilters::test_overdue_badge_after_pay_off', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-38': ('Pass (2026-12-07, Manik Pharma B-1)', '', 'tests/sale/customer/test_due_collection_more.py::TestDueCollectFilters::test_payment_history_type_filter', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-39': ('Pass (2026-12-07, Manik Pharma B-1)', '', 'tests/sale/customer/test_due_collection_more.py::TestDueCollectFilters::test_sale_due_follows_customer_due_date', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-40': ('Pass (2026-12-07, Manik Pharma B-1)', '', 'tests/user_management/permissions/test_sale_screens_by_role.py::TestSaleScreensByRole::test_staff_payment_recorded_by', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-41': ('Pass (2026-12-07, Manik Pharma B-1)', '', 'tests/user_management/permissions/test_sale_screens_by_role.py::TestSaleScreensByRole::test_staff_cannot_cancel_payment_without_permission', 'Due collection, runs of 2026-12-03 to 2026-12-07.'),
    'TC-SALE-DC-42': ('Fail BUG-SALE-112 (Dues 0 / 30 / 50: the opened sale got nothing)', 'BUG-SALE-112', 'tests/sale/customer/test_due_collection.py::TestAllocation::test_pay_due_remainder_goes_to_oldest', 'Due collection, 2026-12-07.'),
})


def _status(cell: str) -> str:
    c = cell.replace("*", "").strip().lower()
    for key, val in (("fail", "Fail"), ("pass", "Pass"), ("blocked", "Blocked")):
        if c.startswith(key):
            return val
    return "Not Run"


def load(TC) -> list:
    out = []
    bug_sev = {b["Bug ID"]: b["Severity"] for b in json.loads(BUGS.read_text(encoding="utf-8"))} if BUGS.exists() else {}
    for line in DOC.read_text(encoding="utf-8").splitlines():
        if not line.startswith("| TC-SALE-"):
            continue
        c = [x.strip() for x in line.strip().strip("|").split("|")]
        tid, scn, steps, exp, pri, st = c[0], c[1], c[2], c[3], c[4], c[5]
        module, feature = SECTIONS[tid.split("-")[2]]
        status = _status(st)
        actual, bug, ev, rem = ACTUAL.get(tid, ("", "", "", ""))
        if not bug and status == "Fail":                       # RN rows carry the bug id in the Status cell
            m = re.search(r"BUG-[A-Z]+-\d+", st)
            bug = m.group(0) if m else ""
        if not actual and tid.startswith("TC-SALE-RN-"):
            actual = st.replace("**", "")
        if status == "Blocked":
            rem = (rem + " Requirement gap - needs a product-owner answer or a missing account.").strip()
        out.append(TC(
            id=tid, module=module, feature=feature, sub=scn, scenario=scn, desc=scn + ".",
            steps=steps or "Set up the scenario as described in Test Scenario, then observe the result.", expected=exp, ttype=_type(scn, steps), priority=PRIORITY[pri],
            severity=bug_sev.get(bug, PRIORITY[pri]) if status == "Fail" else "", status=status, actual=actual,
            data=DATA, precond=PRECOND, evidence=ev, bug=bug, remarks=rem,
        ))
    return out
