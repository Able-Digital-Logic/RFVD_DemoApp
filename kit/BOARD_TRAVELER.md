> Background sheet of the board project (receipt, inspection, hand-fit). Where it differs from the experiment cards, the cards count. Its links point into the project repository and do not open from this kit.

# Rev A board traveler: order, receipt, depanel and hand-fit

One copy per assembled board. This traveler covers the board from the JLC order to the start of bring-up; it ends where the bring-up traveler begins: [Project/06_verification/BRINGUP_REV_A.md](../../../../Project/06_verification/BRINGUP_REV_A.md) §9 (stage 0 onward). Designators, DNP list and X-ray list come from [fab_notes.txt](fab_notes.txt), generated from the board.
**Related:** [ORDER_CHECKLIST.md](ORDER_CHECKLIST.md), [CPL_ROTATIONS.md](CPL_ROTATIONS.md), ECO-005 §4-§5 (DC anchors, U.FL adapters), ECO-006 (J702 ESD, approved 2026-10-16).

```
RFVD Rev A board traveler (fab and assembly)                Board serial: ________   Frame no. (1-2): ____
Release tag: ______________   Board ID (tools/board_id.py at the tag): ____________   Release zip: ______________
JLC order no. ____________   Order date ________   PCB qty 5 frames / PCBA qty 2 frames   Ship date ________

A  Receipt                                         Operator ____ Date ____
  [ ] carton and ESD bag intact; humidity card read: ____ %     [ ] bare frames counted: ____ of 3 unassembled
  [ ] JLC X-ray / AOI reports filed (if ordered): ____________
  [ ] order number text or mark position as ordered (ORDER_CHECKLIST.md section 1)

B  Inspection before depanel (magnifier or microscope, both sides; photograph both sides)
  [ ] DNP pads empty, no paste: C1101 [ ]  R705 [ ]  R1106 [ ]  R1402 [ ]  SH1-SH5 [ ]
  [ ] U702 not placed (left out of the order): pads bare, no paste [ ]
  [ ] L1101: XEL4020 bar on pad 2, SW2 (upper pad at y 110.76) [ ]
  [ ] fitted, not DNP (soft-start cap of U1301): C1308 [ ]
  [ ] pin 1 / polarity per CPL_ROTATIONS.md "check in the preview" list, each ticked: ______________________
  [ ] polarity: C602 (+) [ ]  D801-D804 [ ]  D1001 [ ]  D1101 [ ]  Y401 pin 1 [ ]
  [ ] bridges on fine pitch: U401 (0.5 mm) [ ]  U1101 (0.4 mm) [ ]  U702 [ ]  U1001 [ ]  J801 (0.5 mm) [ ]
  [ ] J1101 shell legs soldered; no bridge to U1501 or TP1102 on the bottom side [ ]   J601, J801, J802 latches free [ ]
  [ ] J701, J702 centre joints: no bridge (mask web removed by CAM, gerber_net-D04) [ ]
  [ ] H1201/H1202 pads empty (DNP on Rev A, ECO-007) [ ]

C  Depanel                                         Operator ____ Date ____
  [ ] cut the 4 mouse-bite tabs with a nibbler or saw; never snap (C1311, C1302, C201, C1303, C1304 sit 3.36-4.96 mm from the E tabs)
  [ ] remove the bite stubs with a file to the board edge; no copper exposed; clean dust with IPA
  [ ] re-inspect the parts nearest the tabs: C1311 [ ]  C1302 [ ]  C201 [ ]  C1303 [ ]  C1304 [ ]  C604 [ ]  C302 [ ]

D  Hand-fit steps (each only if the lead approved it; record "n/a" otherwise)
  D1  U702 ADL5511ACPZ-R7 (left out of the JLC order; every Rev A board, before bring-up)
      [ ] practised on a bare frame     [ ] part DigiKey 505-ADL5511ACPZ-R7CT-ND, lot ____________
      [ ] pads bare ENIG in the photo confirmation and at receipt
      [ ] Sn42/Bi57.6/Ag0.4 paste (TS391LT), SMD291 flux; bottom preheater 90-130 C; hot air <= 200 C (SAC305 melts at 217 C)
      [ ] pin 1 and the 1.6 x 1.6 mm exposed pad seated; no bridge under magnification; clean flux
  D2  ECO-006 option b: ESD suppressor at R705 (approved 2026-10-16 with EZAEG3A50AV; fitting PGB1010603MR is a team decision)
      [ ] team decision recorded: ____________________
      [ ] wrist strap and mat; board unpowered; U.FL ports open
      [ ] PGB1010603MR, DigiKey F2594CT-ND, lot ____________ (design part EZAEG3A50AV unavailable when the parts were requested)
      [ ] 0603 land R705 at -135 deg: pad 1 = Net-(J702-In) at (137.49, 58.83), pad 2 = GND at (136.32, 60.00), board mm
      [ ] flux, tin one pad, place, reflow both pads (iron or hot air), no bridge to the J702 pad
      [ ] inspect under magnification; clean flux
      [ ] measure the DC anchor R706 + R702 (3000 ohm) with the low-power ohms range (ECO-005 section 4): ______ ohm
          (the suppressor's listed leakage is 1 nA, so it does not change the reading)
      [ ] record: fitted before CAL-002 Procedure B [ ]
  D3  ECO-005 decision 1: shield clips S0911-46R on SH1-SH5, only if bring-up test M5 asks for a cover  [ ] n/a  [ ] fitted
  D4  U.FL-to-SMA adapters on J701 and J702: fitted at bring-up step 0.2 (BRINGUP_REV_A.md), not here
  D5  H1201, H1202 M2 x 5.0 mm standoffs: both, square to the board, only before a shield is mounted  [ ] n/a  [ ] fitted

E  Hand-over to bring-up                           Operator ____ Date ____
  [ ] board serial label applied     [ ] this sheet filed with the board record
  [ ] continue on the bring-up traveler: BRINGUP_REV_A.md section 9, stage 0

Rework history (date, what, who, re-test done)
  ______________________________________________________________________________________________
```

**Hand-fit D1 and D2 are active.** JLC had no U702 at the order, so it is fitted here before bring-up ([ASSEMBLY_NOTES](ASSEMBLY_NOTES.md) §1). ECO-006 options (a) + (b) were approved on 2026-10-16 with EZAEG3A50AV, which was unavailable when the parts were requested. JLC leaves R705 empty (DNP); the suppressor goes on before CAL-002 Procedure B. PGB1010603MR is rated 24 V DC, equal to the 24 V pk input limit, so it has no margin, and fitting it is a team decision. The handling procedure in ECO-006 §4(a) (also in BRINGUP_REV_A.md §1) applies in every session, before and after the fit.
