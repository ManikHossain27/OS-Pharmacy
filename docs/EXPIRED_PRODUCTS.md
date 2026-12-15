# Expired Products - test cases

Screen: **Expired Products** (`/expired-products`). Run 2026-12-14 and 2026-12-15 on staging, mainly in Manik Pharma B-1 (602), as Owner. The tables in section 3 are the single source
for the Excel report (`tools/expired_cases.py` reads them).

**Result: 77 pass, 23 fail, 1 not run, of 101 cases.** 18 bugs logged (BUG-EXP-*): 17 open, BUG-EXP-012 closed as not a bug.

## 1. How the screen works (seen on the site)

- Expired = expiry date up to and including today (by the owner's rule today should still be valid, BUG-EXP-015). The ranges 1 week, 2 weeks and 1 month add up (a batch in 1 week is also in 1 month) and leave out expired batches. Batches without an expiry date are never listed.
- Tiles show pieces in brackets, batches and cost. The sidebar badge counts different products with expired stock.
- Search: name, generic, strength, type. Batch number and company are not searched. Filters, page and range are kept in the address.
- Tick boxes and Return to supplier need Inventory Return VIEW and CREATE. Returned rows go to Inventory Return with their full quantity; the cart is replaced, not added to.
- Dashboard 'Expiring Soon' and My Products 'Expiring ≤90d' follow Product Config > Expired Notification Days.

## 2. How to run

`PHARMACY_NAME="Manik Pharma B-1" PHARMACY_ID=602 python -m pytest tests/expired_products` and `QA_STAFF_LABEL=b1 python -m pytest tests/user_management/permissions/test_expired_products_by_role.py`.
The run buys its own batches of 'QA EXP ...' products and cancels or writes them off at the end. Run TC-EXP-089 in a pharmacy with fewer than six expired batches (B-2, 604).

## 3. Test cases

### 3.1 List and buckets, security

| ID | Scenario | Steps | Expected | Pri | Status | Actual | Bug | Remarks |
|---|---|---|---|---|---|---|---|---|
| TC-EXP-001 | the sidebar link opens the page with its title, tiles, filters, chips and columns, without errors | Click Expired Products in the sidebar | Title, four tiles, quick ranges, filters and six columns; no page error | P1 | Pass | As expected |  |  |
| TC-EXP-002 | every bucket holds exactly the batches inside its limit (each side of 0, 7, 14, 30 days) | Buy batches expiring -400 to +366 days; read each range | Expired = up to yesterday; then up to 7, 14 and 30 days (today: TC-EXP-096) | P1 | Pass | As expected |  |  |
| TC-EXP-003 | the chips show the same batches on the screen | Click each quick range | The same batches as the server list; only that range is lit | P1 | Pass | As expected |  |  |
| TC-EXP-004 | tiles and chips equal the sum of the listed batches (batches, pieces, cost) | Add up the listed batches; compare with tile and range count | Batches, pieces and cost are equal | P1 | Pass | As expected |  |  |
| TC-EXP-005 | a row shows product, strength, type, generic, batch, company, pieces, cost, supplier and phone | Read one row | Product, strength, type, generic, batch, company, pieces, cost, supplier and phone are right | P1 | Pass | As expected |  |  |
| TC-EXP-006 | free pieces count in the quantity while the value stays the paid cost | Buy 2 boxes + 1 free piece; read the row | 13 pieces, Tk 200 | P2 | Pass | As expected |  |  |
| TC-EXP-007 | the status label counts calendar days and the date is the batch's expiry date | Read the labels of -400, -30, -1, +1, +7 and +30 days | 'Expired Nd ago' / 'Nd left' and the right date | P1 | Pass | As expected |  |  |
| TC-EXP-008 | the server's daysLeft agrees with the date (tomorrow = 1), as the Dashboard prints it | Read daysLeft from the server for -30, -1, 1, 7, 30 days | The same numbers as the dates | P2 | Fail | daysLeft 0, 6, 29, -1, -30. A batch that expires tomorrow has 0 days left. On the Dashboard of B-2 (604) Expiring Stock shows 26, 48, 62 and 80 days left; Expired Products shows 27, 49, 63 and 81 for the same batches. | BUG-EXP-003 |  |
| TC-EXP-009 | rows are ordered by expiry date, soonest first | Read the order of the rows | Soonest expiry first | P2 | Pass | As expected |  |  |
| TC-EXP-010 | a batch without an expiry date is in no bucket | Buy a batch without expiry date | In no range | P1 | Pass | As expected |  |  |
| TC-EXP-011 | only batches with stock are listed, each once | Read every range | Only batches with stock, each once | P1 | Pass | As expected |  |  |
| TC-EXP-012 | the sidebar badge equals the number of different products with expired stock | Compare the sidebar badge with the list | Number of different products with expired stock | P2 | Pass | As expected |  |  |
| TC-EXP-013 | Expires within N days lists the batches of that window | Type 1, 8, 90, 365 days | Only batches that expire in that window | P1 | Pass | As expected |  |  |
| TC-EXP-014 | typing 7, 14 or 30 lights the chip; clearing the box goes back to Expired | Type 7, 14, 30; clear the box | The matching range lights; back to Expired when cleared | P2 | Pass | As expected |  |  |
| TC-EXP-015 | 0, a negative number and letters do not give a wrong window | Type 0, -3, abc | 1 day, or the default list | P2 | Pass | As expected |  |  |
| TC-EXP-016 | a number above 365 becomes 365 (or is refused), not its first digits | Type 366, 400, 1000 | 365, or a message | P2 | Fail | 366 -> 36, 500 -> 50, 1000 -> 100, 365 over 365 -> 36. The list silently shows the shorter window, so batches that expire later are missed. | BUG-EXP-004 | 400 and 1000 passed once in three runs |
| TC-EXP-017 | a decimal number of days gives no technical error | Type 2.5 | No technical error | P2 | Fail | Message 'days should be of type java.lang.Integer', and the list says 'No expired products found'. | BUG-EXP-002 | Passed once in five attempts |
| TC-EXP-018 | the list API checks its parameters | Send wrong types and negative days to the list API | 400 for wrong types; no rows for negative days | P3 | Pass | As expected |  |  |
| TC-EXP-019 | page size 0 and a negative page are refused with 400, not a server error | Send size=0 and page=-1 to the list API | 400 | P3 | Fail | 500 'Unexpected error occurred.' with the internal message 'Page size must not be less than one' / 'Page index must not be less than zero'. | BUG-EXP-006 |  |
| TC-EXP-020 | an expiry moment later today is still sellable stock, not expired | Buy a batch that expires 20 minutes from now | Not in Expired; in the 1 day window | P2 | Pass | As expected |  |  |
| TC-EXP-021 | the empty state shows when a bucket has no batch | Search a product that does not exist | 'No expired products found', no selection bar | P3 | Pass | As expected |  |  |
| TC-EXP-022 | a server error or no network shows a message, the page does not go blank | Make the requests fail (500, no network) | An error message; the page stays up | P2 | Pass | As expected |  |  |
| TC-EXP-023 | no horizontal overflow of the page at laptop, tablet and phone width | Open at 1366, 768 and 390 px | No sideways scrolling; tiles and ranges not cut off | P2 | Pass | As expected |  |  |
| TC-EXP-024 | the row's Return to supplier icon can be reached and named by keyboard / screen reader | Inspect the row's return icon | Has a role, a name and keyboard focus | P3 | Fail | The icon is skipped by Tab and has no accessible name. | BUG-EXP-007 |  |
| TC-EXP-025 | the list and the totals are refused without a login | Call the list and totals without a token | 401 | P1 | Pass | As expected |  |  |
| TC-EXP-026 | an unknown pharmacy id gives 404 and no data; SQL text in the search finds nothing | Use an unknown pharmacy id; search SQL text | Refused; nothing found | P1 | Pass | As expected |  |  |
| TC-EXP-027 | typing 365 again over 365 keeps 365 | Set 365, type 365 over it | Stays 365 | P2 | Fail | 366 -> 36, 500 -> 50, 1000 -> 100, 365 over 365 -> 36. The list silently shows the shorter window, so batches that expire later are missed. | BUG-EXP-004 |  |
| TC-EXP-028 | while another bucket loads, the old rows are not shown as if they belonged to it | Switch the range while the answer is slow | Loading sign, or old rows removed | P2 | Fail | '≤ 1 week' is lit over 34 expired rows; no loading sign. | BUG-EXP-013 |  |
| TC-EXP-029 | after a failed load the page does not go on to say 0 and 'No expired products found' | Let the load fail and wait for the message to close | The page does not claim there is no expired stock | P2 | Fail | 'Expired (0) 0 batches Tk 0.00' and 'No expired products found'. | BUG-EXP-014 |  |
| TC-EXP-096 | a batch that expires today is valid for the whole day: not in Expired, but in the 1 week range (owner, 2026-12-14) | Buy a batch that expires today; read Expired and 1 week | Not in Expired; in 1 week until the end of the day | P1 | Fail | The batch is in Expired with the label 'Expired 0d ago' and in none of the other ranges. Tiles and badge count it as expired. | BUG-EXP-015 |  |

### 3.2 Search and filters

| ID | Scenario | Steps | Expected | Pri | Status | Actual | Bug | Remarks |
|---|---|---|---|---|---|---|---|---|
| TC-EXP-030 | search by product name: full, part, any case, spaces around | Search full name, part, lower case, with spaces around | The product's batches only | P1 | Pass | As expected |  |  |
| TC-EXP-031 | search finds a product that has no generic name | Search the exact name of a product without a generic | Its batches are listed | P1 | Fail | 'No expired products found'. QA EXP BETA is found the same way. | BUG-EXP-001 |  |
| TC-EXP-032 | search by generic, strength and type, as the box promises | Search a generic, a strength, a type | All products that match | P1 | Pass | As expected |  |  |
| TC-EXP-033 | '%' in the search does not break the page | Type % | The page stays usable | P2 | Fail | The page goes blank | BUG-SEARCH-001 | The page goes blank |
| TC-EXP-034 | '_' is searched as a character, not as 'any character' | Type _ | Only names that contain it | P3 | Fail | Products without an underscore are listed (e.g. 3 BION). | BUG-EXP-005 |  |
| TC-EXP-035 | quotes, HTML, Bangla and very long text give an empty list without an error | Search a quote, HTML, Bangla text, 500 letters | Empty list, no error | P3 | Pass | As expected |  |  |
| TC-EXP-036 | Company filter | Choose a company | Only that company's batches | P1 | Pass | As expected |  |  |
| TC-EXP-037 | Supplier filter, one and two suppliers | Choose one, then two suppliers | Only their batches | P1 | Pass | As expected |  |  |
| TC-EXP-038 | search, supplier and a bucket work together | Combine a range, a search and a supplier | Only rows that meet all three | P2 | Pass | As expected |  |  |
| TC-EXP-039 | Reset Filters clears every filter, the bucket and the page | Set every filter, press Reset Filters | All cleared, Expired lit, page 1 | P2 | Pass | As expected |  |  |
| TC-EXP-040 | filters survive a reload and the Company filter still shows the company's name | Filter, reload the page | Filters kept, company name shown | P2 | Fail | The box shows '294'. | BUG-EXP-008 |  |
| TC-EXP-041 | changing a filter goes back to page 1 | On page 2, search | Back to page 1 | P2 | Pass | As expected |  |  |
| TC-EXP-042 | hand-edited URL values do not break the page | Edit the address with wrong values | The page opens without an error | P3 | Pass | As expected |  |  |
| TC-EXP-048 | search finds a batch number (owner, 2026-12-14) | Search a batch number from the list | The row of that batch | P2 | Fail | 'No expired products found'. | BUG-EXP-016 |  |

### 3.3 Paging

| ID | Scenario | Steps | Expected | Pri | Status | Actual | Bug | Remarks |
|---|---|---|---|---|---|---|---|---|
| TC-EXP-043 | pages do not overlap or skip rows; the pager text is right | Read all pages with 10 rows | No row missing or doubled; pager text right | P1 | Pass | As expected |  |  |
| TC-EXP-044 | Next / Previous and the page size | Next, Previous, 20 per page | Right rows and pager | P2 | Pass | As expected |  |  |
| TC-EXP-045 | a page past the end shows the last page (or page 1), not an empty table | Open page 99 | The last page, or page 1 | P2 | Fail | Empty table with 'No expired products found'; the pager reads 'Showing 21-20 of 20' (or 981-34 of 34). | BUG-EXP-009 |  |
| TC-EXP-046 | 520 more expired batches: list, tile, last page and Select all (which reads 500 at a time) stay right | Buy 520 expired batches; open, last page, Select all | Totals, last page and selection are right | P2 | Pass | As expected |  | One purchase with 520 batches, cancelled afterwards |

### 3.4 Selection

| ID | Scenario | Steps | Expected | Pri | Status | Actual | Bug | Remarks |
|---|---|---|---|---|---|---|---|---|
| TC-EXP-050 | the selection bar appears with the first tick, counts the rows and goes away with the last | Tick and untick two rows | Bar appears, counts and goes away | P2 | Pass | As expected |  |  |
| TC-EXP-051 | the header box ticks the page only; ticks are kept on the next page | Tick the header box, go to the next page | Only the page is ticked; ticks are kept | P2 | Pass | As expected |  |  |
| TC-EXP-052 | Select all items takes every row of the filter on all pages; Deselect all items clears them | Select all items, then Deselect all items | All rows of all pages; then none | P1 | Pass | As expected |  |  |
| TC-EXP-053 | Select all items respects the search | Search, then Select all items | Only the rows found | P1 | Pass | As expected |  |  |
| TC-EXP-054 | ticks made in different buckets are kept together; Deselect all only clears the shown filter | Tick rows in two ranges, Deselect all | Kept together; only the shown range is cleared | P3 | Pass | As expected |  |  |
| TC-EXP-055 | Cancel clears the selection and returns nothing | Tick, press Cancel | Selection cleared, nothing returned | P2 | Pass | As expected |  |  |
| TC-EXP-056 | search, days, chips, filters, Reset and tick boxes are reached with Tab; Space ticks a row | Use Tab and Space only | All filters and tick boxes can be used | P3 | Pass | As expected |  |  |

### 3.5 Return to supplier

| ID | Scenario | Steps | Expected | Pri | Status | Actual | Bug | Remarks |
|---|---|---|---|---|---|---|---|---|
| TC-EXP-060 | the row icon opens Inventory Return with the whole batch in the cart at its cost | Click the row's return icon | Whole batch in the cart at its cost | P1 | Pass | As expected |  |  |
| TC-EXP-061 | several ticked batches go to the cart together, once each | Tick three batches, Return | Each once, right total | P1 | Pass | As expected |  |  |
| TC-EXP-062 | a full return takes the batch off the list, the tile, the badge and the stock and credits the chosen supplier; cancelling it puts all back | Return two batches, then cancel the return | List, tile, badge, stock and supplier move once; cancel puts all back | P1 | Pass | As expected |  |  |
| TC-EXP-063 | a partial return leaves the rest of the batch on the list with its cost | Return 5 of 12 | 7 pieces and Tk 116.67 stay on the list | P1 | Pass | As expected |  |  |
| TC-EXP-064 | more than the batch holds is refused in the cart | Enter 13 of 12 in the cart | Refused with the available quantity | P1 | Pass | As expected |  |  |
| TC-EXP-065 | a batch written off meanwhile cannot be returned from a stale list | Write the batch off, then return it from the open list | Refused with a clear message | P1 | Pass | As expected |  |  |
| TC-EXP-066 | the supplier is not filled in and Complete stays off until one is chosen | Go to checkout without a supplier | Complete is off | P1 | Pass | As expected |  |  |
| TC-EXP-067 | Back from Inventory Return opens the list again with its filters; a new return starts a new cart | Go Back, return another batch | Filters kept; a new cart | P2 | Pass | As expected |  |  |
| TC-EXP-068 | a batch that is only near its expiry can be returned too | Return a batch that expires in 3 days | Accepted; leaves the list | P2 | Pass | As expected |  |  |
| TC-EXP-069 | the return API refuses 0, negative, too many pieces, the same batch twice and an unknown batch | Return 0, -1, 13 of 12, a batch twice, an unknown batch by API | All refused, stock unchanged | P1 | Pass | As expected |  |  |
| TC-EXP-070 | the return API refuses a part of a piece (2.5) | Return 2.5 pieces by API | 400 | P3 | Fail | 201. 2.5 books 2 pieces (4 of 6 left), 1.9 books 1 (5 left). 0.5 is refused. | BUG-EXP-010 |  |
| TC-EXP-071 | a return sent to the API without a supplier is booked on the supplier the batch was bought from | Return without a supplier by API | Booked on the supplier of the purchase | P3 | Pass | As expected |  |  |
| TC-EXP-072 | a whole page of batches from several suppliers goes into one cart with the right total | Select all results and return | All in one cart, right total | P2 | Pass | As expected |  |  |
| TC-EXP-073 | a double click on Complete makes one return; stock and supplier balance move once | Double-click Complete for 3 pieces | One return; stock and supplier move once | P1 | Fail | Two returns (both 201): stock 12 -> 9, supplier credited Tk 100. Cancelling the second return adds 3 pieces back, although it never took any. | BUG-EXP-011 |  |
| TC-EXP-074 | two users return the same batch at the same moment: stock and supplier balance stay in step | Send two returns of one batch at the same moment | Stock and supplier balance agree with the returns booked | P1 | Fail | Two returns (both 201): stock 12 -> 9, supplier credited Tk 100. Cancelling the second return adds 3 pieces back, although it never took any. | BUG-EXP-011 | Whole batch twice: pass. 3 of 12 pieces each: fail |
| TC-EXP-075 | a return with 10% demurrage credits the reduced price; Return Record shows batch, pieces, supplier and demurrage | Return 12 pieces with 10% demurrage; open Return Record | Supplier credited Tk 180; the record shows the details | P2 | Pass | As expected |  |  |
| TC-EXP-098 | the return is saved but its answer is lost (connection drops): trying again does not credit the supplier a second time | Return 3 of 12 pieces; drop the server's answer; click Complete again | One return: stock 12 -> 9, supplier credited Tk 50 | P1 | Fail | The message 'Error: Network Error' appears and the checkout stays open with the cart. Trying again books a second return (both 201): stock 12 -> 6, supplier credited Tk 100. | BUG-EXP-018 | The lost answer is simulated in the browser |
| TC-EXP-099 | a return without demurrage is accepted; 10% added later with Edit Return lowers the supplier credit only (owner, 2026-12-15) | Return 12 pieces (Tk 200) from Expired Products with Demurrage empty; Inventory Return Record > Edit Return > 10% > Save Changes | Credit 200, then 180; stock unchanged by the edit; record and details show Tk 20 / Tk 180 | P1 | Pass | As expected |  |  |
| TC-EXP-100 | Edit History says who changed the demurrage, from what to what | Add 10%; open Edit History | Name, time, Demurrage 0% -> 10%, Final Price 200 -> 180 | P2 | Pass | As expected |  |  |
| TC-EXP-101 | the demurrage can be changed again (Tk 30) and taken away again | Edit to 10%, then Tk 30, then empty | Credit 180, 170, 200 | P1 | Pass | As expected |  |  |
| TC-EXP-102 | fewer pieces and demurrage in one edit: the pieces go back to the batch, the credit follows both | Edit 12 to 6 pieces and 10% | Credit 90; the batch is on Expired Products again with 6 pieces | P1 | Pass | As expected |  |  |
| TC-EXP-103 | demurrage over 100 %, negative or above the return total is refused in an edit too, and nothing moves | Edit by API: 100.01%, -1%, Tk 201, Tk -1 | 400; credit and stock unchanged | P2 | Pass | As expected |  |  |
| TC-EXP-104 | a cancelled return cannot be given demurrage: not offered on the screen, refused by the server | Cancel the return; open its menu; edit by API | Edit Return is off; API refuses; nothing moves | P1 | Pass | As expected |  |  |
| TC-EXP-105 | a double click on Save Changes, or a second try after a lost answer, applies the demurrage once | Double-click Save Changes; drop the answer and save again | Credit 180 once | P1 | Pass | As expected |  | Unlike a new return (BUG-EXP-011, BUG-EXP-018) |
| TC-EXP-106 | two users save a different demurrage at the same moment: the balance agrees with the saved return | Send 10% and 50% at the same moment | Supplier credit = final price of the return | P1 | Pass | As expected |  | 1 run |
| TC-EXP-107 | two products in one return, 12.5%: added later gives the same result as entered at once, and as the screen shows | Return 2 batches (Tk 275.50); 12.5% at once; the same added later | The same demurrage, final price and credit | P2 | Pass | As expected |  |  |
| TC-EXP-108 | demurrage added later that leaves a final price of 0 is refused, as for a new return (product owner, BUG-INV-044) | Edit to 100%, and to Tk 200 of Tk 200 | Refused with a message; credit stays 200 | P2 | Fail | Saved (200): final price 0, supplier credited Tk 0, 12 pieces gone. A new return with the same demurrage is accepted too (201). | BUG-INV-044 |  |

### 3.6 Other screens

| ID | Scenario | Steps | Expected | Pri | Status | Actual | Bug | Remarks |
|---|---|---|---|---|---|---|---|---|
| TC-EXP-080 | buying a batch with a past expiry puts it on the list, the tile and the badge count | Buy a batch with a past expiry | Batch, pieces and cost are added | P1 | Pass | As expected |  |  |
| TC-EXP-081 | cancelling the purchase takes its batch off the list | Cancel that purchase | The batch leaves the list | P1 | Pass | As expected |  |  |
| TC-EXP-082 | Stock Adjust (Missing / Destroyed) lowers the quantity and value; all pieces take the row away | Write off 5 pieces, then the rest (Missing, Destroyed) | 7 pieces, then the row is gone | P1 | Pass | As expected |  |  |
| TC-EXP-083 | correcting the expiry in Edit Inventory moves the batch to the right bucket | Change the expiry of a purchase to +5 days | The batch moves to 1 week | P1 | Pass | As expected |  |  |
| TC-EXP-084 | a sale takes the near-expiry batch first and lowers its row; the expired batch is not touched | Sell a product with an expired, a near and a later batch; cancel the sale | The near batch is sold first; cancel gives it back | P1 | Pass | As expected |  |  |
| TC-EXP-085 | My Products shows the same expired pieces | Compare My Products 'Expired' | The same pieces | P2 | Pass | As expected |  |  |
| TC-EXP-086 | the My Products card keeps its label 'Expiring ≤90d' whatever Product Config says (owner, 2026-12-15) | Set Expired Notification Days to 30; read the card on My Products | 'Expiring ≤90d' | P2 | Pass | As expected |  | Expected result changed by the owner on 2026-12-15 (BUG-EXP-012 closed, not a bug); result from the run of 2026-12-15 |
| TC-EXP-087 | Product Config > Expired Notification Days drives the Dashboard 'Expiring Soon' count, not this page | Set Expired Notification Days to 0, 7, 30 | Dashboard 'Expiring Soon' follows; this page does not change | P2 | Pass | As expected |  |  |
| TC-EXP-088 | Dashboard Expiring Stock lists the soonest batches with the same label as this page | Compare Dashboard Expiring Stock | The soonest batches in the same order | P2 | Pass | As expected |  |  |
| TC-EXP-089 | a batch that is not expired has the same days left on the Dashboard and on this page (run in a pharmacy with few expired ones) | Compare days left on the Dashboard and here (B-2) | The same number | P2 | Fail | daysLeft 0, 6, 29, -1, -30. A batch that expires tomorrow has 0 days left. On the Dashboard of B-2 (604) Expiring Stock shows 26, 48, 62 and 80 days left; Expired Products shows 27, 49, 63 and 81 for the same batches. | BUG-EXP-003 | Run in B-2 (604) |
| TC-EXP-095 | Expired Notification Days starts with 30 in a new pharmacy (owner, 2026-12-14) | Open a new pharmacy; read Product Config > Expired Notification Days | 30 | P2 | Not Run |  |  | Needs a new pharmacy |
| TC-EXP-097 | a batch is still sold on its expiry date, before later batches (owner, 2026-12-14) | Buy one batch that expires today and one later; sell 2 pieces; cancel the sale | The batch that expires today is sold first | P1 | Fail | Only today's batch: the product is not offered on the Sale screen, and the API refuses the sale with 400 'Not enough sellable stock ... 0 sellable (expired batches can't be sold)'. With a later batch: 2 pieces are taken from the later batch, today's batch stays at 3. | BUG-EXP-017 |  |

### 3.7 Roles and subscription

| ID | Scenario | Steps | Expected | Pri | Status | Actual | Bug | Remarks |
|---|---|---|---|---|---|---|---|---|
| TC-EXP-090 | without the permission there is no menu item, the URL is refused and both APIs answer 403 | Role without the permission | No menu, page refused, APIs 403 | P1 | Pass | As expected |  |  |
| TC-EXP-091 | VIEW only: the list opens without tick boxes and return icons, and the return API answers 403 | Role with VIEW only | List without tick boxes and return; return API 403 | P1 | Pass | As expected |  |  |
| TC-EXP-092 | VIEW plus Inventory Return VIEW and CREATE: rows can be ticked and sent to the return cart | Role with VIEW and Inventory Return VIEW + CREATE | Rows can be returned | P1 | Pass | As expected |  |  |
| TC-EXP-093 | a plan without the Expired Products feature does not open the page (plan answer edited in the browser; screen only) | Remove the feature from the plan answer (browser only) | The page does not open | P2 | Pass | As expected |  | Screen only: the plan answer was edited in the browser. The server check needs a pharmacy on such a plan |
| TC-EXP-094 | a pharmacy whose subscription has ended gets 402 from the list and the totals | Ask a pharmacy whose subscription has ended | 402 | P2 | Pass | As expected |  |  |
| TC-EXP-109 | adding demurrage later needs Inventory Return Record EDIT: without it Edit Return is off, the edit page is refused and the API answers 403 | Staff role with and without EDIT | Only the role with EDIT may edit | P1 | Pass | As expected |  |  |
| TC-EXP-110 | a role without the right to cancel is not offered Cancel Return | Staff role with Inventory Return Record VIEW only; open the row menu | No Cancel Return | P3 | Fail | Cancel Return is in the menu; the server refuses it (403). | BUG-INV-057 |  |

## 4. Coverage limits

- Main browser: Chromium. The main flows also passed in Firefox (26 tests) and, after a fix of the tests' waiting time, in WebKit (Safari's engine).
- Not tested: whether the server refuses a pharmacy whose plan lacks Expired Products; a real Safari or a real phone (only screen widths were checked).
- Observation, not logged as a bug: with about 40 rows on the page a search or a new range needs 3-4 s (Chromium) or 4-5 s (WebKit) until the rows change; most of it passes before the request is sent. Staging runs a development build and the browser was automated, so this should be measured on a production build.

## 5. Owner answers (2026-12-14, points 3 and 4: 2026-12-15)

1. A batch is valid for the whole of its expiry date and expires the day after. The page lists it as expired a day early (BUG-EXP-015) and it cannot be sold on that day (BUG-EXP-017).
2. The search must also find batch numbers (BUG-EXP-016).
3. 'Expiring Soon' (Dashboard) and the 'Expiring' card (My Products) follow Product Config > Expired Notification Days, with 30 days as the default. The setting only controls what the system notifies; the Expired Products page filters by its own ranges. The label 'Expiring ≤90d' is correct as it is (2026-12-15, BUG-EXP-012 closed).
4. Demurrage is not mandatory when expired stock is returned; the seller edits the return and applies it later (TC-EXP-099..109).
