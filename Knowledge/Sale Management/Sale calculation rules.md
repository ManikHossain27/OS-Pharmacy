# Use this document only for the Sale calculation: how a sale's price, discount, round-off, payment, customer balance, loyalty points, cost and profit are worked out. For the requirements, refer to `Sale management.md`.

These rules come from the sale calculation model of the system. They are written in plain words so anyone can follow them.
They are coded in `utils/sale/sale_calc.py` and checked against the model's own example in `tests/sale/calc/test_sale_calc_oracle.py`.

---

## How to read this document

- **Piece (pc)** is one tablet / bottle / strip. **Box** is a box that holds a fixed number of pieces ("Pcs per Box").
- All money is in Tk. Nothing is rounded except the **Final Price**, which is rounded to a whole taka.
- `round(x)` means the normal rounding: 2.4 becomes 2, 2.5 becomes 3 (a half goes up, away from zero).
- **Wallet** is what the customer already has with us:
  - a **positive** wallet is an **Advance** (the customer has money with us);
  - a **negative** wallet is a **Due** (the customer owes us).
  - The Customer List screen shows it the other way round (Due positive, Advance negative). This document always uses the wallet sign above.
- A **line** is one batch of one product. A product sold from two batches has two lines.

---

## Step 1: Customer type

```
Walk-in    = the customer is empty or "Walk-in"
Registered = any other customer
```

A walk-in has no wallet, no points and no balance:

```
Walk-in:  wallet = 0, loyalty points = 0, loyalty discount = 0, points earned = 0, no Due, no Advance
```

---

## Step 2: Price of each line

Prices are kept per **box**. The price of one piece is the box price divided by the pieces in the box:

```
Price per piece = Price per box / Pcs per box
```

The price per box comes from the Retail list in Retail mode and from the Wholesale list in Wholesale mode.

```
Quantity (in pieces) = pieces sold + boxes sold x Pcs per box

Line gross price     = pieces sold x Price per piece  +  boxes sold x Price per box
```

Order totals:

```
Total Qty   = add up the Quantity of every line
Total Price = add up the Line gross price of every line      (before any discount)
Total Items = number of DIFFERENT products sold              (a product sold from 2 batches counts once)
```

Example: A4 has 10 pcs per box and a retail price of 300 per box. Price per piece = 300 / 10 = 30. Selling 50 pcs gives 50 x 30 = 1500.

---

## Step 3: Discounts

### 3.1 Special discount (a discount on one product)

The special discount is typed on a line but works for the whole product. First add up what was typed for the product:

```
Product special = add up the special discount typed on all lines of that product
Product gross   = add up the Line gross price of all lines of that product
```

Then the line's special discount is:

```
If Product special is 0:           no special discount
If Product special is 1 or less:   Special discount = Line gross price x Product special          (0.10 means 10 %)
If Product special is more than 1: Special discount = Line gross price / Product gross x Product special   (a flat Tk amount, shared by value)
```

Example: product gross 1800, flat special 90, a line of gross 1500 gets 1500 / 1800 x 90 = 75.

### 3.2 General discount (a discount on the whole order)

It is taken only from products that have **no special discount**. This is the exclusion rule.

```
Eligible gross  = add up the Line gross price of the lines whose product has no special discount

General discount (whole order) = Eligible gross x General percent + General flat amount
                                 but never below 0 and never more than the Eligible gross

General discount of a line = General discount (whole order) x Line gross price / Eligible gross
                             (a line of a product that has a special discount gets 0)
```

Example: eligible gross 1000, General percent 10 % and flat 20. Discount = 1000 x 0.10 + 20 = 120. A line of gross 400 gets 120 x 400 / 1000 = 48.

### 3.3 Result of the discounts

```
Line discount     = Special discount + General discount of the line
Line net price    = Line gross price - Line discount        (never below 0)

Net Total         = add up the Line net price of every line
Discount Amount   = add up the Line discount of every line
```

---

## Step 4: Loyalty points (registered customers only)

```
Loyalty discount = smaller of (points to redeem, points the customer has) / points per 1 Tk

Points earned    = whole number part of (Total Price / Tk per 1 point)        <- on the price BEFORE discounts

New points       = points the customer has - points redeemed + Points earned
```

Example: customer has 50 points, redeems 30, 10 points = 1 Tk, 100 Tk = 1 point, Total Price 600.
Loyalty discount = 30 / 10 = 3. Points earned = 600 / 100 = 6. New points = 50 - 30 + 6 = 26.
A customer who holds 10 points and asks to redeem 30 can only redeem 10 (discount 1 Tk).

---

## Step 5: Card commission, Final Price and round-off

A card payment can carry a commission. It is a percentage of the part of the payment made **by card** (not of the whole bill):

```
Card commission = Card amount x Card commission percent         (1.75 % is typed in the model as 0.0175)
```

```
Final Price = round(Net Total - Loyalty discount + Card commission)               (always a whole taka)

Round Off   = Final Price - (Net Total - Loyalty discount + Card commission)      (negative if rounded down, positive if rounded up)
```

Example: Net Total 145.35, no loyalty, no card. Final Price = round(145.35) = 145. Round Off = 145 - 145.35 = -0.35.

Example with a card: Net Total 300, Tk 200 paid by card at 1.75 %. Commission = 200 x 0.0175 = 3.50. Final Price = round(303.50) = 304, Round Off = +0.50.

The commission is passed on to the card company: it is **not** part of the Sale figure and **not** part of the profit (only the Round Off is
shared into the line profits, Step 7). It is part of what the customer pays, so it is in the Treasury.
When the **whole** bill is paid by card, the card amount itself includes the commission: Card amount = Net Total / (1 - percent).
The website does this: Tk 100 at 2 % gives a card payment of 102.04, a commission of 2.04 and a Final Price of 102.

The checkout screen starts with "Paid = Final Price". The customer may pay another amount.

---

## Step 6: Payment, wallet and settlement

The customer's wallet is used automatically against the bill.

```
Deficit = Final Price - Paid - wallet           (if this is negative, the Deficit is 0)
Surplus = Paid + wallet - Final Price           (if this is negative, the Surplus is 0)
```

A Due (negative wallet) makes the Deficit bigger, because the old Due is added to what must be settled.

For a **registered** customer:

```
Customer Due     = Deficit
Customer Advance = Surplus
New wallet       = wallet + Paid - Final Price
```

For a **walk-in** the Due and Advance are always 0.

**Settlement status** (compare Paid with the Final Price):

| Paid compared with Final Price | Walk-in customer | Registered customer |
| :--- | :--- | :--- |
| Paid = Final Price | Completed Sale | Completed Sale |
| Paid is less | **Less & Sale** | **Due & Sale** |
| Paid is more | **Profit & Sale** | **Advance & Sale** |

- Walk-in, paid less: the shortfall is waived (the bill is cut to what was paid).
- Walk-in, paid more: the extra is kept as profit.
- Registered, paid less: the shortfall becomes the customer's Due.
- Registered, paid more: the extra becomes the customer's Advance.

---

## Step 7: Cost and profit

Each piece is costed at the purchase price of **the batch it came from** (earliest expiry first, FEFO).

```
Cost of line (COGS) = Quantity x Purchase cost per piece of the batch
Total COGS          = add up the Cost of every line

Base profit of line = Line net price - Cost of line
```

Some amounts belong to the whole order, not to one line. They are called the **order adjustment**:

```
Order adjustment = Loyalty discount
                   + (Walk-in only)  Deficit
                   - (Walk-in only)  Surplus
```

- The loyalty discount always reduces profit.
- For a **walk-in**, a waived shortfall reduces profit and a kept surplus increases it.
- For a **registered** customer, the Due or Advance does **not** change profit.

The adjustment is shared between the lines by their share of the sale:

```
Line share = Line net price / Net Total

Line profit  = Base profit of line - Order adjustment x Line share + Round Off x Line share

Order profit = add up the Line profit of every line
```

**FEFO rule:** the batch with the earliest expiry must be sold first. A line is wrong if its batch expires before a batch of the same product that was sold earlier.
(Column V "FEFO Order": a line without an expiry date, or the first line of a product, is never flagged.)
**Below cost:** a line is below cost when the list price of one piece (Retail or Wholesale, by mode) is lower than its purchase cost per piece.
(Column U "Below Cost?": it looks at the list price, not at the price after discounts, and is blank for a line that sells nothing.)

---

## Step 7a: Refund of a returned item (SRS 7.2)

A returned piece is refunded at what it really brought in, not at its list price:

```
Line realised value      = Line net price - Order adjustment x Line share + Round Off x Line share     (= Line profit + Cost of line)
Net realised piece price = add up the Line realised value of every line of the product / pieces of the product sold
Refund                   = Net realised piece price x pieces returned
```

- A product sold from two batches is priced over both of its lines together.
- Returning every item refunds exactly the Final Price **less the card commission** (the commission is not refunded).
- Example (SRS 7.2): A 2 pcs at 100, B 1 pc at 300, general discount Tk 50 (A gets 200 / 500 = 40 % of it, Tk 20). A realised = 180,
  so 1 pc of A refunds 90, not 100.
- The model codes this as `refund(result, product, pieces)` in `utils/sale/sale_calc.py`.

---

## Step 8: What a sale changes in the books

| Figure | Change after the sale |
| :--- | :--- |
| Treasury (cash in) | plus **Paid** (the money that really came in, not the Final Price; it includes any card commission) |
| Sale | plus **Net Total** (after line and general discounts, before loyalty and round-off) |
| Due Sale | plus **Customer Due** |
| Profit | plus **Order profit** |
| Stock Value | minus **Total COGS** |
| Stock Unit | minus **Total Qty** |
| Customer balance | becomes **wallet + Paid - Final Price** (Advance positive, Due negative) |
| Customer points | becomes **New points** |

---

## Worked example (all steps together)

Retail mode. Registered customer with an **Advance of Tk 639** and 0 points. No discounts. The customer pays **1200**.
(10 points = 1 Tk, 100 Tk = 1 point.)

| Line | Product and batch | Quantity | Price | Cost per piece | Cost | Line profit |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | A4, batch expiring 2026-11-10 | 50 pcs | 50 x 30 = 1500 | 22.5 | 1125 | 375 |
| 2 | A2 | 5 pcs | 5 x 50 = 250 | 40 | 200 | 50 |
| 3 | A4, batch expiring 2026-11-30 | 10 pcs | 10 x 30 = 300 | 15.8415841584 | 158.4158 | 141.5842 |

(A4: 10 pcs per box, 300 per box, so 30 per piece. A2: 5 pcs per box, 250 per box, so 50 per piece.)

```
Total Items      = 2   (A4 and A2)
Total Qty        = 50 + 5 + 10 = 65
Total Price      = 1500 + 250 + 300 = 2050
Discount Amount  = 0
Loyalty discount = 0
Final Price      = round(2050 - 0) = 2050,   Round Off = 0

Deficit          = 2050 - 1200 - 639 = 211          -> the Advance of 639 is used up and 211 is still unpaid
Surplus          = 0
Status           = Due & Sale (registered, paid less)
Customer Due     = 211
New wallet       = 639 + 1200 - 2050 = -211         -> the customer now owes 211

Total COGS       = 1125 + 200 + 158.4158 = 1483.4158
Order adjustment = 0   (registered customer: Due does not change profit)
Order profit     = 375 + 50 + 141.5842 = 566.5842

Points earned    = whole part of (2050 / 100) = 20      -> new points 20
```

Books: Treasury +1200, Sale +2050, Due Sale +211, Profit +566.5842, Stock Value -1483.4158, Stock Unit -65.

---

### The workbook's current example (with a general discount and a card commission)

The workbook itself now holds a different example from the one above: the same three lines, a general discount of **2 %**, Tk **880** of
the payment by card at **1.75 %**, Paid **980**, customer Manik (Advance 639).

```
Total Price      = 1383 + 276.6 = 1659.60          (A4 at 276.6 a box in this version)
Discount Amount  = 1659.60 x 0.02 = 33.192
Card commission  = 880 x 0.0175 = 15.40
Final Price      = round(1626.408 + 15.40) = round(1641.808) = 1642,   Round Off = +0.192
Deficit          = 1642 - 980 - 639 = 23          -> Due & Sale, Customer Due 23
Order profit     = 343.184158416                  (the commission is not profit; the +0.192 round off is)
Points earned    = whole part of (1659.60 / 100) = 16
```

`tests/sale/calc/test_sale_calc_oracle.py` reads these inputs from the workbook and checks every result cell, the books (column Q) and the
Below Cost / FEFO Order flags. `tests/sale/calc/test_sale_calc_workbook_formulas.py` pins the formulas at their cells, so a change to
the workbook layout fails there first.

---

## Things to know about the model (how it behaves at the edges)

These are not extra rules: they are what the model's formulas do in special cases. A tester should know them before judging a result.

1. **A line whose batch has no stock is ignored.** If the batch's stock is 0 or empty, the line's quantity and price are 0.
2. **A purchase cost of 0 hides the boxes.** The model works out pieces per box by dividing the box cost by the piece cost. If the batch's purchase cost per piece
   is 0, that division fails and the **boxes sold from that batch count as 0 pieces** (pieces sold are still counted). The **price still includes those boxes**,
   so the customer is charged for boxes that the stock, the cost and the profit do not see. A batch with a cost of 0 should be sold in pieces.
3. **A special discount of 1 or less is a percentage.** The model cannot tell "Tk 1" from "100 %": a typed value of 1 or less is always a fraction
   (0.25 = 25 %, 1 = 100 %). A flat Tk special discount must be **more than 1** to be read as money.
4. **The percentages are fractions.** In the model the general discount percent is typed as 0.10 for 10 %, and the special discount fraction the same way.
   (The website takes 10 for 10 %.)
5. **If every product has a special discount, the general discount is 0.** There is nothing left for it to be taken from.
6. **The general discount can never take the eligible products below zero**, and a line's net price can never go below zero.
7. **Points are earned on the price before discounts**, so a discounted sale earns the same points as the same sale without the discount.
8. **A Due wallet is paid first.** A customer who owes 100 and pays exactly the Final Price of a new bill still owes the old 100 (Deficit = 100).

---

## Quick checks a tester can do by hand

1. **Paid = Final Price:** no Due and no Advance.
2. **Registered, Advance 100, bill 50, paid 0:** Deficit = 50 - 0 - 100 = 0, so the Advance pays the bill. New wallet = 100 + 0 - 50 = 50 Advance.
3. **Registered, Due 100, bill 50, paid 20:** Deficit = 50 - 20 + 100 = 130. New wallet = -100 + 20 - 50 = -130, a Due of 130.
4. **Walk-in, bill 50, paid 40:** Less & Sale. The bill is cut to 40 and profit falls by 10. **Paid 60:** Profit & Sale and profit rises by 10.
5. **General discount 10 % when one product has a special discount:** only the other products lose 10 %.
6. **Wholesale mode:** every price comes from the Wholesale list (per box, or per box divided by pieces per box for one piece).
7. **The Final Price is always a whole taka.** The Round Off is the small difference, and it is shared into the line profits by their share of the sale.
