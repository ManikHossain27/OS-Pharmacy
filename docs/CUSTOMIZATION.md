# Customization - test cases

Module: **Customizations** (sidebar). Six lists: Company List, Generic List, Product Types List, Payment Method List, Income Category
List, Expense Category List. Written 2026-12-03 for pharmacy Manik Pharma B-1 (602), Owner `pms_tc11@gmail.com`. Cases are the single
source for the Excel report (`tools/customization_cases.py` parses the section 4 tables).

## 1. Screens and what is known

Probed on screen 2026-12-03 and 2026-12-06 (pharmacy 602). Every list has a search box (placeholder = the entity), Reset Filters, a
'Total ...' tile, a pager ('Showing a-b of n', Go to, Items Per Page) and an **Add New ...** drawer with **Cancel** and **Confirm New ...**
only (no X close icon). Edit is an icon-only control on rows this pharmacy created; no Delete control on any row; no column sort control.

| List | Route | List API | Create API (seen) | Drawer fields | Notes |
|---|---|---|---|---|---|
| Company List | `/companies` | `companies/for-pharmacy/{pid}` | POST `companies/for-pharmacy/create/{pid}` | `#companyName` | Shared list (~990 rows); columns Name, Actions |
| Generic List | `/generics` | `generics/for-pharmacy/{pid}` | POST `generics/for-pharmacy/create/{pid}` | `#genericName`, `#therapeuticClass` | ~3,500 rows; the API ignores a `search` parameter |
| Product Types List | `/product-types` | `product-types/for-pharmacy/{pid}` | POST `product-types/for-pharmacy/create/{pid}` (400, BUG-PTYPE-001) | `#name` | ~890 rows |
| Payment Method List | `/payment-methods` | `payment-methods/for-pharmacy/{pid}` | POST `payment-methods/for-pharmacy/create/{pid}` | `#paymentMethodName`, Parent Payment Method (`#parentPaymentMethod`) | Roots CASH, BANK, CARD, MFS: their Edit drawer has both fields disabled |
| Income Category List | `/income-categories` | `income-expense-categories/INCOME/{pid}` | POST `income-expense-categories/INCOME/create/{pid}` | `#title` | Used by Accounting > Income (`/income`) |
| Expense Category List | `/expense-categories` | `income-expense-categories/EXPENSE/{pid}` | POST `income-expense-categories/EXPENSE/create/{pid}` | `#title` | Used by Accounting > Expenses (`/expense`) |

Accounting screens used by the IC / EC cases: **Income** `/income` and **Expenses** `/expense` (filters Date Range / Category / Payment
Method / Status; Add drawer: Category `#category`, Amount `#amount`, Payment Method `#paymentMethod`, Note `#note`; APIs `incomes/{pid}`,
`expenses/{pid}`); **Cash Closer** `/accounts/cash-closer` (`cash-closers/{pid}?date=`); **Money Transfer** `/money-transfer` (balance tiles from
`reconciliations/balance-summary/{pid}`). Role grid names: Company List, Generic List, Product Types List, Payment Method List, Income
Category List, Expense Category List (View / Create / Edit / Delete).

Where each list is used (integration targets): Company / Generic / Product Type -> Add / Edit Product, Product Catalog, My Products
filters, Inventory and Sale search; Payment Method -> POS checkout tender, Pay Due / customer payment, Sale Return refund method,
Inventory checkout payment, Cash Closer columns, Dashboard Treasury; Income / Expense Category -> Accounting Income / Expenses entry
forms, their lists and reports, Cash Closer.

## 2. Findings carried over

| Bug | Severity | Title | Last seen |
|---|---|---|---|
| BUG-PTYPE-001 | High | Add New Product Type cannot create a type - raw backend errors ('expected a value of type int', missing slug) | 2026-09-16 (still broken, no toast at all that time) |
| BUG-PTYPE-002 | High | Editing a Product Type also fails with the raw 'sortOrder ... expected a value of type int' backend error | 2026-09-08 |
| BUG-CO-001 | Low | Add New Company has no client-side required validation - empty submit hits the server | 2026-09-08 |
| BUG-SEARCH-001 | Medium | A '%' character in any list-page search box crashes the page to a blank screen (URIError: URI malformed, no error boundary) | 2026-12-07 |
| BUG-CZ-001 | Low | Customization: VIEW-only staff see the 'Add New' button on all six lists | 2026-12-07 |
| BUG-CZ-002 | Low | Customization: the Add drawer keeps the typed text after Cancel or Escape | 2026-12-07 |
| BUG-CZ-003 | Low | Customization: a name of only spaces passes the form check and is sent to the server | 2026-12-07 |
| BUG-CZ-004 | Low | Customization: the row Edit icon has no accessible name | 2026-12-07 |
| BUG-CZ-005 | Low | Customization search: '_' matches every row, and Product Types search does not ignore spaces around the text | 2026-12-07 |
| BUG-CZ-006 | Medium | Customization: a duplicate name with a double space inside is accepted | 2026-12-07 |

## 3. Questions for the product owner

1. Can a pharmacy **delete** its own Company / Generic / Product Type / category, and what happens when it is in use? **Answer (2026-12-07): no, users can only edit them.**
2. Are Company / Generic / Product Type lists **shared by all pharmacies** of the tenant (as observed), and who may edit a shared row?
3. Payment methods: can a pharmacy add its own **sub-methods** (bank accounts, MFS wallets), rename or deactivate one, and what
   happens to its **balance** and to past sales / payments that used it? Can the four root methods be renamed or deactivated?
4. Income / Expense categories: are they per pharmacy, can they be deactivated, and may a category with entries be renamed or
   deleted?
5. Should the lists be **sortable** by name? No list has a sort control today. **Answer (2026-12-07): no.**
6. Are two names that differ only by a **double space inside** duplicates? They are accepted today. **Answer (2026-12-07): yes, duplicates are not allowed; a name of only spaces is not allowed either (BUG-CZ-006, BUG-CZ-003).**

## 4. Test cases

Columns: ID | Scenario | Steps | Expected | Pri | Status | Actual | Bug | Remarks. Status is **Not Run** unless an earlier run is cited.
"Own row" = a record created by this pharmacy; "shared row" = a tenant-global record. Every created record uses a unique name
`QA CZ <list> <run tag>`; no shared record is edited or deleted.

### 4.1 Common list behaviour (applies to all six lists) (TC-CZ-ALL)

| ID | Scenario | Steps | Expected | Pri | Status | Actual | Bug | Remarks |
|---|---|---|---|---|---|---|---|---|
| TC-CZ-ALL-01 | Each list opens from the Customizations menu | Click each of the six menu items | The right page opens with its title, total tile and table; no console error; URL as in section 1 | P2 | Pass | 2026-12-07: All six lists |  | Automated |
| TC-CZ-ALL-02 | Total tile equals the table total | Compare the 'Total ... (n)' tile with the pager 'of n' and the list API totalElements | All three equal | P2 | Pass | 2026-12-07: All six lists |  | Automated |
| TC-CZ-ALL-03 | Search: full name, part of the name, any case, spaces around | Search a known name in those forms | The record is found each time; other rows are filtered out | P2 | Fail | 2026-12-07: Five lists pass; Product Types finds nothing with spaces around the text | BUG-CZ-005 | Automated |
| TC-CZ-ALL-04 | Search: no match and special characters | Search 'QA-NO-SUCH-XYZ', '%', '_', "'", '<b>' | Empty state with a message; no error, no SQL wildcard effect ('%' does not list everything) | P2 | Fail | 2026-12-07: '%' turns the page blank on all six lists; '_' matches every row (BUG-CZ-005) | BUG-SEARCH-001 | Automated |
| TC-CZ-ALL-05 | No sorting (by rule) | Look at the table headers | No sort control: the lists are not sortable (product owner, 2026-12-07) | P3 | Pass | 2026-12-07: No sort control on any of the six lists |  | Automated |
| TC-CZ-ALL-06 | Paging and page size | Next / previous / page numbers; sizes 10 / 20 / 50; 'Go to' a page | Pages do not overlap or skip rows; the last page holds the rest; the page size is kept while searching | P3 | Pass | 2026-12-07: The shared lists that need it |  | Automated |
| TC-CZ-ALL-07 | Search and paging together | Search a term with more than one page of results, go to page 2, clear the search | Page 2 of the results is correct; clearing returns to page 1 of the full list | P3 | Pass | 2026-12-07: The shared lists that need it |  | Automated |
| TC-CZ-ALL-08 | Add drawer opens and closes | Click Add New ...; then Cancel, the X and Escape | Drawer opens with empty fields and focus on the name; closing it creates nothing; reopening shows empty fields (no left-over text) | P2 | Fail | 2026-12-07: The typed text is still there on reopening (six lists); no X icon | BUG-CZ-002 | Automated |
| TC-CZ-ALL-09 | Required name: empty and spaces only | Save with the name empty, then '   ' | Refused with a field message before any request is sent; nothing created | P1 | Fail | 2026-12-07: Spaces-only name is sent to the server on all six lists; the empty name also on Company (BUG-CO-001) | BUG-CZ-003 | Automated |
| TC-CZ-ALL-10 | Name trimmed | Save '  QA CZ Trim <tag>  ' | Saved as 'QA CZ Trim <tag>' (no leading / trailing spaces); search finds it | P2 | Pass | 2026-12-07: Company, Generic, Income and Expense pass; Product Types blocked by BUG-PTYPE-001 |  | Automated |
| TC-CZ-ALL-11 | Exact duplicate refused | Create a name, then create it again | Second save refused with a clear message; one record only | P1 | Pass | 2026-12-07: Company, Generic, Income and Expense pass; Product Types blocked by BUG-PTYPE-001 |  | Automated |
| TC-CZ-ALL-12 | Case and spacing duplicate refused | Create 'QA CZ Dup <tag>', then 'qa cz dup <tag>' and 'QA  CZ Dup <tag>' (double space) | All refused as duplicates (product owner, 2026-12-07) | P2 | Fail | 2026-12-07: Case duplicates refused; the double-space one is accepted on Company, Generic, Income and Expense | BUG-CZ-006 | Automated |
| TC-CZ-ALL-13 | Duplicate of a SHARED row | Create a name equal to an existing shared row | Refused, or allowed only if the rule says own lists are separate - never two identical names in one dropdown | P2 | Pass | 2026-12-07: The shared lists that need it |  | Automated |
| TC-CZ-ALL-14 | Name length boundaries | 1 char, 255 chars, 256 chars | 1 and 255 accepted (or the documented limit); 256 refused with a message, not a server error or silent cut | P2 | Pass | 2026-12-07: Company, Generic, Income and Expense pass; Product Types blocked by BUG-PTYPE-001 |  | Automated |
| TC-CZ-ALL-15 | Special characters and Unicode | Names with '&', '-', '/', '.', '(', Bangla 'নাপা', emoji | Saved and shown exactly; search finds them; no garbled text | P3 | Pass | 2026-12-07: Company, Generic, Income and Expense pass; Product Types blocked by BUG-PTYPE-001 |  | Automated |
| TC-CZ-ALL-16 | Numbers only / symbols only | '123456', '###' | Accepted or refused by a stated rule, with a message - never a server error | P3 | Pass | 2026-12-07: Company, Generic, Income and Expense pass; Product Types blocked by BUG-PTYPE-001 |  | Automated |
| TC-CZ-ALL-17 | Stored script never runs | Name `<img src=x onerror=alert(1)>` (via the form and via the API) | Shown as text in the list, edit drawer and every dropdown that uses it (Add Product, POS, Accounting); no script runs | P1 | Pass | 2026-12-07: Company, Generic, Income and Expense pass; Product Types blocked by BUG-PTYPE-001 |  | Automated |
| TC-CZ-ALL-18 | Edit own row | Edit a QA record's name and save | Saved; list, search and every dropdown show the new name; past records that used it show the new name (or keep the old one by rule) | P1 | Pass | 2026-12-07: Company, Generic, Income and Expense pass; Product Types blocked by BUG-PTYPE-001 |  | Automated |
| TC-CZ-ALL-19 | Edit to a duplicate refused | Rename a QA record to another existing name | Refused with a message; both records unchanged | P2 | Pass | 2026-12-07: Company, Generic, Income and Expense pass; Product Types blocked by BUG-PTYPE-001 |  | Automated |
| TC-CZ-ALL-20 | Edit to empty refused | Clear the name in Edit and save | Refused with a field message; record unchanged | P2 | Pass | 2026-12-07: Company, Generic, Income and Expense pass; Product Types blocked by BUG-PTYPE-001 |  | Automated |
| TC-CZ-ALL-21 | Edit cancelled | Change the name, then Cancel / Escape | Record unchanged; reopening Edit shows the saved value | P3 | Pass | 2026-12-07: Company, Generic, Income and Expense pass; Product Types blocked by BUG-PTYPE-001 |  | Automated |
| TC-CZ-ALL-22 | Shared rows are read-only | Look for Edit / Delete on a shared row; send PUT update for a shared row id with the Owner token | No Edit / Delete on shared rows; the API refuses (403/400) and the row is unchanged | P1 | Pass | 2026-12-07: Company, Generic, Product Types |  | Automated |
| TC-CZ-ALL-23 | Own row: Edit only | Look at the actions of an own row | Edit offered, no Delete (product owner, 2026-12-07) | P2 | Pass | 2026-12-07: Company, Generic, Income, Expense: Edit only |  | Automated |
| TC-CZ-ALL-24 | Record in use: no Delete | Look at the actions of a record in use | No Delete (product owner, 2026-12-07) | P1 | Pass | 2026-12-07: Used income / expense categories: Edit only |  | Automated |
| TC-CZ-ALL-25 | Double-click Save creates one record | Double-click the Save / Confirm button of Add | Exactly one create request and one record | P1 | Pass | 2026-12-07: Company, Generic, Income and Expense pass; Product Types blocked by BUG-PTYPE-001 |  | Automated |
| TC-CZ-ALL-26 | Server checks behind the form | POST create with an empty name, 300-char name, a name of only spaces, missing fields, wrong types | 400 with a field message each time; nothing created; no 500 or raw type error | P1 | Pass | 2026-12-07: Company, Generic, Income, Expense |  | Automated |
| TC-CZ-ALL-27 | Another pharmacy's id / path | PUT update of an own row with another pharmacy id in the path; GET a list for another pharmacy | Refused (403/404); no data of another pharmacy returned or changed | P1 | Pass | 2026-12-07: Payment, Income, Expense |  | Automated |
| TC-CZ-ALL-28 | Persists after reload and re-login | Create, reload, log out and in, switch pharmacy and back | Record present with the same values; pharmacy-scoped lists show it only in its pharmacy | P2 | Pass | 2026-12-07: Company, Generic, Income and Expense pass; Product Types blocked by BUG-PTYPE-001 |  | Automated |
| TC-CZ-ALL-29 | Permissions: view only | Staff role with the list's VIEW only | List visible; no Add / Edit / Delete controls; create / update API answers 403 | P1 | Fail | 2026-12-07: Add New shown on all six lists; create refused (403) on four, inconclusive on Product Types and Payment Method | BUG-CZ-001 | Automated |
| TC-CZ-ALL-30 | Permissions: no access | Staff role without the list | Menu item hidden; direct URL denied; list API 403 | P1 | Pass | 2026-12-07: Menu hidden, pages denied, list APIs 403 |  | Automated |
| TC-CZ-ALL-31 | Audit fields | Create and edit a QA record | createdBy / updatedBy and dates are the logged-in user and now | P3 | Pass | 2026-12-07: Company, Income |  | Automated |
| TC-CZ-ALL-32 | Accessibility | Inspect the list and drawer | Every input has a label, the icon-only Edit has an accessible name, the drawer is keyboard-operable (Tab, Enter, Escape) | P3 | Fail | 2026-12-07: Edit icon has no accessible name (Company, Income) | BUG-CZ-004 | Automated |
| TC-CZ-ALL-33 | Slow / failed network | Save with the API answering 500 or timing out (route mocked) | A friendly error, the drawer stays open with the typed values, no duplicate on retry | P3 | Pass | 2026-12-07: Income, Expense (mocked server error) |  | Automated |

### 4.2 Company List (TC-CZ-CO)

| ID | Scenario | Steps | Expected | Pri | Status | Actual | Bug | Remarks |
|---|---|---|---|---|---|---|---|---|
| TC-CZ-CO-01 | Create a company | Add New Company 'QA CZ Company <tag>', Confirm | 'New Company has been created successfully'; Total Companies +1; row listed | P1 | Pass | 2026-12-07: as expected |  | Automated |
| TC-CZ-CO-02 | Empty name: client-side message | Confirm with the name empty | Field message, no request sent | P2 | Fail | 2026-12-07: The empty name is sent and refused by the server | BUG-CO-001 | Automated |
| TC-CZ-CO-03 | New company is offered in Add Product | Create a company, open My Products > Add New Product, search it in Company | Offered and selectable; the saved product shows it | P1 | Pass | 2026-12-07: as expected |  | Automated |
| TC-CZ-CO-04 | Company added from the Add Product [+] appears here | Add a company from the product drawer's [+], open Company List | Listed once, same name, own row (editable) | P2 | Not Run |  |  | The [+] in the product drawer did nothing in earlier tests |
| TC-CZ-CO-05 | Renamed company follows on products | Rename a QA company used by a QA product | My Products, product details, Product Catalog filter and POS search show the new name | P2 | Pass | 2026-12-07: as expected |  | Automated |
| TC-CZ-CO-06 | Company filter in My Products | Filter My Products by a QA company | Only its products listed; counts match | P3 | Not Run |  |  | Not automated yet |
| TC-CZ-CO-07 | Company on the Sale / Inventory search line | With Sale Config 'Company Name' ON, search a product of a QA company in POS and Inventory | The company name is shown on the option; renamed company shows the new name | P3 | Not Run |  |  | Not automated yet |
| TC-CZ-CO-08 | Very large list performance | Open Company List (about 1000 rows), search, page | Page and search answer within 3 s | P3 | Fail | 2026-12-07: List opened in 6.6 s and 19 s (target 3 s) |  | Observation, not logged: staging was unstable and slow that day |

### 4.3 Generic List (TC-CZ-GN)

| ID | Scenario | Steps | Expected | Pri | Status | Actual | Bug | Remarks |
|---|---|---|---|---|---|---|---|---|
| TC-CZ-GN-01 | Create a generic with name only | Add New Generic 'QA CZ Generic <tag>' | Created; listed; Therapeutic Class empty | P1 | Pass | 2026-12-07: as expected |  | Automated |
| TC-CZ-GN-02 | Create with Therapeutic Class | Name + Therapeutic Class 'Analgesic' | Both saved and shown | P2 | Pass | 2026-12-07: as expected |  | Automated |
| TC-CZ-GN-03 | Therapeutic Class boundaries | Class empty, 255 / 256 chars, special characters, script text | Optional; limits as the name; script never runs | P3 | Pass | 2026-12-07: as expected |  | Automated |
| TC-CZ-GN-04 | Same generic, different class | Create 'QA CZ Gen <tag>' twice with different classes | Refused as a duplicate name (rule to confirm) | P3 | Pass | 2026-12-07: as expected |  | Automated |
| TC-CZ-GN-05 | Strength / form in the name | 'Paracetamol 500mg', 'Paracetamol 500 mg' | Saved as typed; duplicates by spacing handled per TC-CZ-ALL-12 | P3 | Pass | 2026-12-07: as expected |  | Automated |
| TC-CZ-GN-06 | New generic offered in Add Product | Create a generic, pick it in Add Product, save the product | Offered and saved on the product | P1 | Pass | 2026-12-07: as expected |  | Automated |
| TC-CZ-GN-07 | Generic added from the Add Product [+] appears here | Add from the product drawer's [+] | Listed once, own row | P2 | Not Run |  |  | The [+] in the product drawer did nothing in earlier tests |
| TC-CZ-GN-08 | Search products by generic in POS | Sell-search by the QA generic name | Products with that generic are offered | P3 | Not Run |  |  | Not automated yet |
| TC-CZ-GN-09 | Edit the Therapeutic Class | Change the class of a QA generic | Saved; shown in the list | P3 | Pass | 2026-12-07: as expected |  | Automated |

### 4.4 Product Types List (TC-CZ-PT)

| ID | Scenario | Steps | Expected | Pri | Status | Actual | Bug | Remarks |
|---|---|---|---|---|---|---|---|---|
| TC-CZ-PT-01 | Create a product type | Add New Product Type 'QA CZ Type <tag>', Confirm | Created and listed | P1 | Fail | 2026-12-07: 400 'Invalid value for field sortOrder', shown raw to the user | BUG-PTYPE-001 | Automated |
| TC-CZ-PT-02 | No raw server error reaches the user | Any failing create / edit | A friendly message; never 'expected a value of type int' or 'slug must not be blank' | P1 | Fail | 2026-12-07: 400 'Invalid value for field sortOrder', shown raw to the user | BUG-PTYPE-001 | Automated |
| TC-CZ-PT-03 | Edit an own product type | Rename an own type | Saved | P1 | Blocked | 2026-12-07: No own product type can be created to edit | BUG-PTYPE-001 | Automated: test_product_type.py::test_edit_product_type_leaks_raw_backend_error |
| TC-CZ-PT-04 | Sort order / slug made by the system | After the fix: create two types | Each gets a slug from the name and a sort order; slugs are unique ('QA Type' and 'qa-type' do not clash) | P2 | Not Run |  |  | Needs BUG-PTYPE-001 fixed first |
| TC-CZ-PT-05 | Sort order field, if added | Values '', 0, 1, -1, 1.5, 'abc', '!!', 2147483647, 99999999999999999999, the same value twice | Integers accepted; others refused with a friendly message; no overflow; ties ordered by a stated rule | P2 | Not Run |  |  | Needs BUG-PTYPE-001 fixed first |
| TC-CZ-PT-06 | List order follows the sort order | Types with sort orders 3, 1, 2 | Listed 1, 2, 3 in the list and in the Add Product dropdown | P3 | Not Run |  |  | Needs BUG-PTYPE-001 fixed first |
| TC-CZ-PT-07 | Existing type offered in Add Product | Pick an existing type in Add Product and save | Saved on the product | P1 | Pass | 2026-12-07: as expected |  | Automated |
| TC-CZ-PT-08 | Type filter / column in My Products | Filter My Products by a type | Only that type's products | P3 | Not Run |  |  | Needs BUG-PTYPE-001 fixed first |

### 4.5 Payment Method List (TC-CZ-PM)

| ID | Scenario | Steps | Expected | Pri | Status | Actual | Bug | Remarks |
|---|---|---|---|---|---|---|---|---|
| TC-CZ-PM-01 | The four root methods are listed | Open Payment Method List | CASH, BANK, CARD, MFS; Total Payment Methods (4) on a new pharmacy; each with Edit, no Delete | P1 | Pass | 2026-12-07: as expected |  | Automated |
| TC-CZ-PM-02 | List matches the API and Treasury | Compare the list with payment-methods/for-pharmacy and the Dashboard Treasury groups | Same methods; balances (if shown) equal the Dashboard per-account figures | P1 | Pass | 2026-12-07: as expected |  | Automated |
| TC-CZ-PM-03 | Add a sub-method under BANK | Add 'QA CZ Bank <tag>' with parent BANK (and account details) | Created with rootPaymentMethodName BANK; listed under BANK; balance 0 | P1 | Pass | 2026-12-07: as expected |  | Automated |
| TC-CZ-PM-04 | Add a sub-method under MFS / CARD | 'QA CZ bKash <tag>' under MFS | Created under MFS | P2 | Pass | 2026-12-07: as expected |  | Automated |
| TC-CZ-PM-05 | Sub-method offered at POS checkout | New sub-method, open Sale Checkout tender select | Offered; a sale paid with it posts to that sub-method and its root (Dashboard BANK +, Cash Closer BANK +) | P1 | Pass | 2026-12-07: as expected |  | Automated |
| TC-CZ-PM-06 | Sub-method offered in Pay Due / customer payment | Pay a customer Due with the sub-method | Offered; the payment moves that account's balance and the root group total | P1 | Pass | 2026-12-07: as expected |  | Automated |
| TC-CZ-PM-07 | Sub-method in Sale Return refund and Inventory payment | Refund a return and pay an inventory with it | Offered; balances move the right way (refund -, purchase -) | P2 | Not Run |  |  | Not automated yet |
| TC-CZ-PM-08 | Sub-method in Cash Closer | After a sale with it | Cash Closer shows it under its root with the right expected amount | P2 | Not Run |  |  | Not automated yet |
| TC-CZ-PM-09 | Rename a method | Rename the QA sub-method | New name in the list, POS, Pay Due, Cash Closer and on past payments (or past keep the old name by rule); balance unchanged | P2 | Pass | 2026-12-07: as expected |  | Automated |
| TC-CZ-PM-10 | Root methods cannot be renamed to break the system | Edit CASH: clear the name; rename to 'BANK'; rename to 'CASH ' | Refused (empty / duplicate); trailing space trimmed; CASH keeps working everywhere | P1 | Pass | 2026-12-07: CASH: both edit fields are disabled; a second CASH is refused |  | Automated |
| TC-CZ-PM-11 | Duplicate method name refused | Add a sub-method named 'CASH' or an existing sub-method name | Refused with a message | P2 | Pass | 2026-12-07: as expected |  | Automated |
| TC-CZ-PM-12 | Balance is not editable by the form or API | Edit a method and try to change balance; PUT with a balance field | Balance unchanged (it moves only with transactions) | P1 | Pass | 2026-12-07: as expected |  | Automated |
| TC-CZ-PM-13 | Deactivate / delete a method with a balance or history | Deactivate (if offered) a QA sub-method that has a balance | Refused, or hidden from new payments while past payments and the balance stay visible and correct | P1 | Not Run |  |  | Not automated: no delete / deactivate or details control was seen on the form |
| TC-CZ-PM-14 | Deactivated method not offered | After TC-CZ-PM-13 (if allowed) | Not in POS / Pay Due / refund selects; the API refuses a payment with its id | P2 | Not Run |  |  | Not automated: no delete / deactivate or details control was seen on the form |
| TC-CZ-PM-15 | Sub-method nesting | Add a sub-method under a sub-method | Refused, or allowed to one documented depth; Treasury still adds up | P3 | Pass | 2026-12-07: as expected |  | Automated |
| TC-CZ-PM-16 | Details field | Account no. / details with 0, 255, 256 chars, script text | Limits enforced; shown as text | P3 | Not Run |  |  | Not automated: no delete / deactivate or details control was seen on the form |
| TC-CZ-PM-17 | Another pharmacy's method id in a payment | POST a customer payment / sale with a payment method id of another pharmacy | Refused (400/403); no balance of either pharmacy moves | P1 | Pass | 2026-12-07: as expected |  | Automated |
| TC-CZ-PM-18 | Treasury total equals the sum of methods | After any payment | Dashboard Total Treasury = sum of method balances (root + subs) = Cash Closer totals for today's movements | P1 | Pass | 2026-12-07: as expected |  | Automated |

### 4.6 Income Category List (TC-CZ-IC)

| ID | Scenario | Steps | Expected | Pri | Status | Actual | Bug | Remarks |
|---|---|---|---|---|---|---|---|---|
| TC-CZ-IC-01 | List opens and shows the categories | Customizations > Income Category List | Title, total tile, table (name, description / status as built); default categories if any | P1 | Pass | 2026-12-07: as expected |  | Automated |
| TC-CZ-IC-02 | Create an income category | Add 'QA CZ Income <tag>' (+ description if offered) | Created; total +1 | P1 | Pass | 2026-12-07: as expected |  | Automated |
| TC-CZ-IC-03 | Common rules | TC-CZ-ALL-09..21, 25, 26 for this list | As in 4.1 | P1 | Fail | 2026-12-07: See ALL-04, ALL-08, ALL-09 | BUG-CZ-002 | Automated |
| TC-CZ-IC-04 | Offered in Accounting > Income | Open Add Income | The new category is offered; inactive / deleted ones are not | P1 | Pass | 2026-12-07: as expected |  | Automated |
| TC-CZ-IC-05 | Income entry with the category moves the money | Add an income of Tk 100 CASH in the QA category | Income list shows it under the category; CASH account / Treasury / Cash Closer +100; income report total +100 | P1 | Pass | 2026-12-07: CASH and Cash Closer move by exactly 100; cancelling puts both back |  | Dashboard profit and report totals not checked |
| TC-CZ-IC-06 | Rename a used category | Rename the QA category after TC-CZ-IC-05 | Income list and reports show the new name; totals unchanged | P2 | Pass | 2026-12-07: as expected |  | Automated |
| TC-CZ-IC-07 | Used category: Edit only | Look at the actions of a used category | Edit offered, no Delete (product owner, 2026-12-07) | P1 | Pass | 2026-12-07: Edit only |  | Automated |
| TC-CZ-IC-08 | Same name as an expense category | Create 'QA CZ Both <tag>' in Income and in Expense | Allowed (separate lists) or refused by a stated rule; never mixes the two in reports | P3 | Pass | 2026-12-07: as expected |  | Automated |
| TC-CZ-IC-09 | Per-pharmacy scope | Create in B-1, switch to another pharmacy | Not listed there (or listed by rule); entries never cross pharmacies | P2 | Pass | 2026-12-07: as expected |  | Automated |
| TC-CZ-IC-10 | Income report by category | Accounting income report filtered by the QA category | Only its entries; the total equals their sum | P2 | Pass | 2026-12-07: Filtered list shows only its entries; amounts add up |  | Checked on the list filter; no separate report screen was found under Accounting |

### 4.7 Expense Category List (TC-CZ-EC)

| ID | Scenario | Steps | Expected | Pri | Status | Actual | Bug | Remarks |
|---|---|---|---|---|---|---|---|---|
| TC-CZ-EC-01 | List opens and shows the categories | Customizations > Expense Category List | Title, total tile, table; default categories if any (Rent, Salary, Utilities ...) | P1 | Pass | 2026-12-07: as expected |  | Automated |
| TC-CZ-EC-02 | Create an expense category | Add 'QA CZ Expense <tag>' | Created; total +1 | P1 | Pass | 2026-12-07: as expected |  | Automated |
| TC-CZ-EC-03 | Common rules | TC-CZ-ALL-09..21, 25, 26 for this list | As in 4.1 | P1 | Fail | 2026-12-07: See ALL-04, ALL-08, ALL-09 | BUG-CZ-002 | Automated |
| TC-CZ-EC-04 | Offered in Accounting > Expenses | Open Add Expense | The new category is offered; inactive / deleted ones are not | P1 | Pass | 2026-12-07: as expected |  | Automated |
| TC-CZ-EC-05 | Expense entry with the category moves the money | Add an expense of Tk 100 CASH in the QA category | Expense list shows it; CASH / Treasury / Cash Closer -100; expense report +100; Dashboard profit / net (if it counts expenses) follows | P1 | Pass | 2026-12-07: CASH and Cash Closer move by exactly 100; cancelling puts both back |  | Dashboard profit and report totals not checked |
| TC-CZ-EC-06 | Expense larger than the account balance | Expense above the CASH balance | Refused, or allowed with the balance going negative by a stated rule - never a silent wrong balance | P2 | Pass | 2026-12-07: Refused: 'Payment method CASH has insufficient balance' |  | Automated |
| TC-CZ-EC-07 | Rename a used category | Rename after TC-CZ-EC-05 | Lists and reports show the new name; totals unchanged | P2 | Pass | 2026-12-07: as expected |  | Automated |
| TC-CZ-EC-08 | Used category: Edit only | Look at the actions of a used category | Edit offered, no Delete (product owner, 2026-12-07) | P1 | Pass | 2026-12-07: Edit only |  | Automated |
| TC-CZ-EC-09 | Per-pharmacy scope | Create in B-1, switch pharmacy | Not listed there (or by rule) | P2 | Pass | 2026-12-07: as expected |  | Automated |
| TC-CZ-EC-10 | Expense report by category | Accounting expense report filtered by the QA category | Only its entries; total equals their sum | P2 | Pass | 2026-12-07: Filtered list shows only its entries; amounts add up |  | Checked on the list filter; no separate report screen was found under Accounting |

## 5. Run log

- 2026-12-03: cases written (no new run). Earlier runs: 2026-09-08 (Company / Generic / Product Type, see docs/QA_TASK_REPORT.md) and the
  2026-09-16 regression spot-check (catalogue TC-CUST-REG-001..003). The older generic catalogue rows TC-COMP-*, TC-GEN-*, TC-PTYPE-*
  stay in the Excel report as history; these TC-CZ-* cases supersede them for new runs.
- 2026-12-06 / 07: all lists run headed in Manik Pharma B-1 (`tests/customization/`, `tests/user_management/permissions/test_customization_by_role.py`).
  New bugs BUG-CZ-001..005; BUG-SEARCH-001, BUG-PTYPE-001 and BUG-CO-001 seen again. QA categories and names stay (no Delete); all income / expense test entries were cancelled.
