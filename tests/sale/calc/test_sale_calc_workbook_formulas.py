"""The workbook's formulas themselves, pinned: if someone edits the model, this fails and the rules document and the oracle must be re-checked.

Each entry is the exact text of a formula of ``Knowledge/PMS_Innventory Calculation (Non Rounded).xlsx`` (sheet "Sale") next to the sentence of
``Knowledge/Sale Management/Sale calculation rules.md`` it is written as. No browser.
"""
from __future__ import annotations

import re
import warnings
from pathlib import Path

import openpyxl
import pytest

pytestmark = [pytest.mark.sale, pytest.mark.calc]

WORKBOOK = Path(__file__).resolve().parents[3] / "Knowledge" / "PMS_Innventory Calculation (Non Rounded).xlsx"

# cell -> formula text, with the rule it states. Layout of the revision that added the Card Commission block (C8 %, C9 card amount,
# C10 commission) and moved every header cell one row down.
HEADER = {
    "M2": '=IF(OR(J2="",J2="Walk-in"),"Walk-in","Registered")',                                                   # customer type
    "J3": '=IF(OR(J2="",M2="Walk-in"),0,IFERROR(VLOOKUP(J2,Customer!$A:$B,2,FALSE),0))',                         # wallet, walk-in 0
    "G3": "=O11",                                                                                                  # Total Price = sum of line gross
    "G4": "=SUM(S13:S112)",                                                                                        # Discount Amount
    "G5": '=IF(M2="Walk-in",0,IFERROR(MIN(G9,J6)/C4,0))',                                                          # loyalty discount
    "C10": "=C9*C8",                                                                                               # card commission
    "G6": "=ROUND(T11-G5+C10,0)-(T11-G5+C10)",                                                                     # Round Off
    "G7": "=ROUND(T11-G5+C10,0)",                                                                                  # Final Price
    "M3": "=MAX(G7-G8-J3,0)",                                                                                      # Deficit
    "M4": "=MAX(G8+J3-G7,0)",                                                                                      # Surplus
    "J4": '=IF(M2="Walk-in",0,M3)',                                                                                # Customer Due
    "J5": '=IF(M2="Walk-in",0,M4)',                                                                                # Customer Advance
    "M5": '=IF(G8="","",IF(G8=G7,"Completed Sale",IF(G8<G7,IF(M2="Walk-in","Less & Sale","Due & Sale"),IF(M2="Walk-in","Profit & Sale","Advance & Sale"))))',
    "M6": '=G5+IF(M2="Walk-in",M3,0)-IF(M2="Walk-in",M4,0)',                                                       # order adjustment
    "M7": "=SUM(Z13:Z112)",                                                                                        # Order profit
    "J6": '=IF(M2="Walk-in",0,IFERROR(INDEX(Customer!C:C,MATCH(J2,Customer!A:A,0)),0))',                         # points held, walk-in 0
    "J7": '=IF(M2="Walk-in",0,IF(C5=0,0,FLOOR(G3/C5,1)))',                                                         # points earned on the gross total
    "J8": '=IF(M2="Walk-in",0,J6-MIN(G9,J6)+J7)',                                                                  # new points
    "Q2": "=P2+G8", "Q3": "=P3+T11", "Q4": "=P4+J4", "Q5": "=P5+M7", "Q6": "=P6-W11", "Q7": "=P7-N11",           # the books
}
ROW13 = {
    "H": '=IF(E13=0,"",I13/E13)',                                                                                  # retail price per piece
    "J": '=IF(E13=0,"",K13/E13)',                                                                                  # wholesale price per piece
    "N": '=IF(OR(A13="",C13=0,C13=""),0,L13+M13*IFERROR(G13/F13,0))',                                             # quantity in pieces
    "O": '=IF(OR(A13="",C13=0,C13=""),0,L13*IF($C$6="Wholesale",J13,H13)+M13*IF($C$6="Wholesale",K13,I13))',      # line gross price
    "Q": '=IF(A13="",0,IF(R13=0,IFERROR(MIN(MAX($P$10*$C$2+$C$3,0),$P$10)*O13/$P$10,0),0))',                       # general discount of the line
    "R": '=IF(OR(A13="",N13=0),0,SUMIF($A$13:$A$112,A13,$P$13:$P$112))',                                           # product special
    "S": '=IF(A13="",0,IF(R13<=1,O13*R13,IF(AB13=0,0,O13/AB13*R13))+Q13)',                                         # line discount
    "T": '=IF(A13="",0,MAX(O13-S13,0))',                                                                           # line net price
    "U": '=IF(OR(A13="",C13=0,C13="",N13=0),"",IF(IF($C$6="Wholesale",J13,H13)<F13,"⚠ Below Cost","OK"))',       # below cost
    "V": '=IF(A13="","",IF(D13="","",IF(COUNTIF($A$12:A12,A13)=0,"OK",IF(D13<_xlfn.MAXIFS($D$12:D12,$A$12:A12,A13),"⚠ Check Order","OK"))))',  # FEFO order
    "W": '=IF(A13="",0,N13*F13)',                                                                                  # cost of the line
    "X": '=IF(A13="",0,T13-W13)',                                                                                  # base profit
    "Y": '=IFERROR(IF(A13="",0,T13)/$T$11,0)',                                                                     # line share
    "Z": '=IF(A13="",0,X13-$M$6*Y13+$G$6*AA13)',                                                                   # line profit
    "AA": '=IFERROR(IF(A13="",0,T13)/$T$11,0)',
    "AB": '=IF(OR(A13="",N13=0),0,SUMIF($A$13:$A$112,A13,$O$13:$O$112))',                                         # product gross
}


@pytest.fixture(scope="module")
def sheet():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return openpyxl.load_workbook(WORKBOOK, data_only=False)["Sale"]


def _text(value) -> str:
    return re.sub(r"\s+", "", getattr(value, "text", value) or "")


@pytest.mark.parametrize("cell,formula", list(HEADER.items()), ids=list(HEADER))
def test_header_formula(sheet, cell, formula):
    assert _text(sheet[cell].value) == _text(formula), f"{cell} changed: {sheet[cell].value!r}"


@pytest.mark.parametrize("column,formula", list(ROW13.items()), ids=list(ROW13))
def test_line_formula_and_every_row_uses_it(sheet, column, formula):
    assert _text(sheet[f"{column}13"].value) == _text(formula), f"{column}13 changed: {sheet[f'{column}13'].value!r}"
    for row in range(14, 113):
        # relative references to row 13 follow the row; the FEFO check's "rows above" (row 12) follow it too
        expected = re.sub(r"(?<![\$\d])([A-Z]{1,2})(1[23])\b", lambda m: f"{m.group(1)}{row - 13 + int(m.group(2))}", formula)
        assert _text(sheet[f"{column}{row}"].value) == _text(expected), f"{column}{row} differs from the row-13 formula"


def test_the_inputs_are_what_the_document_says(sheet):
    assert sheet["C6"].value in ("Retail", "Wholesale")
    assert 0 <= sheet["C2"].value <= 1, "the general discount percent is a fraction (0.10 = 10 %)"
    assert sheet["C4"].value == 10 and sheet["C5"].value == 100
    assert 0 <= sheet["C8"].value < 1, "the card commission percent is a fraction (0.0175 = 1.75 %)"
