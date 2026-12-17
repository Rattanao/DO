"""Fill DEM / reefer power / SPECIAL CONTAINER notes into the D/O pages of every PDF in input/,
using CHECK DEM.xlsx (input/ or output/, optional), merge each B/L as D/O -> ATTACHED -> ใบเปิดตู้ / คำร้อง,
and check the ใบเปิดตู้ / คำร้อง against the D/O (vessel, arrival date, CNTR, CNEE, B/L NO., STATUS).
Usage: python fill_do.py [job folder]
Pages that already carry a typed note (annotation) are left untouched.
Output: output/DO-DEM.pdf and output/DO-DEM-PRINT x 2.pdf"""
import glob, json, os, re, struct, sys, datetime
import pymupdf, openpyxl

BASE = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else ".")
SRCS = sorted(glob.glob(os.path.join(BASE, "input", "*.pdf")))
if not SRCS:
    raise SystemExit("ไม่พบไฟล์ .pdf ใน input")
XLS = next((h for d in ("input", "output") for h in sorted(glob.glob(os.path.join(BASE, d, "*DEM*.xlsx")))), None)   # "CHECK DEM.xlsx", "DJCF DEM.xlsx" ...
OUT = os.path.join(BASE, "output", "DO-DEM.pdf")
OUT_PRINT = os.path.join(BASE, "output", "DO-DEM-PRINT x 2.pdf")

def ttc_faces(data):
    """Split a .ttc into standalone .ttf byte strings (no fontTools needed)."""
    n = struct.unpack(">I", data[8:12])[0]
    for off in struct.unpack(f">{n}I", data[12:12 + 4 * n]):
        nt = struct.unpack(">H", data[off + 4:off + 6])[0]
        recs = [struct.unpack(">4sIII", data[off + 12 + 16 * i:off + 28 + 16 * i]) for i in range(nt)]
        head, body, pos = data[off:off + 12], b"", 12 + 16 * nt
        for tag, cs, o, ln in recs:
            head += struct.pack(">4sIII", tag, cs, pos + len(body), ln)
            body += data[o:o + ln] + bytes(-ln % 4)
        yield head + body

def bold_font():
    for ttf in ttc_faces(open("C:/Windows/Fonts/angsana.ttc", "rb").read()):
        f = pymupdf.Font(fontbuffer=ttf)
        if f.is_bold and not f.is_italic:
            return ttf
    raise SystemExit("Angsana New Bold not found")

def fmt(d):
    return d.strftime("%d-%b-%Y").upper()

ata, rows = None, {}
if XLS:
    ws = openpyxl.load_workbook(XLS).active
    grid = list(ws.iter_rows(values_only=True))
    ata = next((r[i + 1] for r in grid for i, v in enumerate(r[:-1]) if v == "ATA"), None)
    h = next(i for i, r in enumerate(grid) if "B/L No." in r)
    col = {str(v).strip(): i for i, v in enumerate(grid[h]) if v}
    rows = {r[col["B/L No."]]: (r[col["REC."]] if "REC." in col else None, r[col["DEM."]]) for r in grid[h + 1:] if r[col["B/L No."]]}
else:
    print("!! ไม่พบ CHECK DEM*.xlsx — เติมได้เฉพาะ SPECIAL CONTAINER หน้าไหนไม่มีวันที่จะแจ้งไว้\n")

ANG = bold_font()
ANG_FONT = pymupdf.Font(fontbuffer=ANG)
arch = pymupdf.Archive(); arch.add((ANG, "angsab.ttf"))
CSS = ("@font-face{font-family:ang;src:url(angsab.ttf);} "
       "p{font-family:ang;font-size:16pt;margin:0;line-height:1.05;} u{text-decoration:underline;}")
# smooth, tapered check mark (filled outline in a unit box, x right / y down): start, then (control, end)
# quadratic pieces; None = straight line. Same shape as TICK in do.html (user, 2026-12-17: "สวยและเนียน")
TICK = [(0.02, 0.56), ((0.10, 0.50), (0.19, 0.59)), (None, (0.38, 0.77)),
        ((0.60, 0.36), (0.95, 0.03)), ((1.01, -0.01), (0.99, 0.06)),
        ((0.66, 0.42), (0.45, 0.95)), ((0.40, 1.03), (0.34, 0.95)), ((0.20, 0.78), (0.02, 0.56))]
def draw_tick(page, x0, y0, w, h):
    P = lambda p: pymupdf.Point(x0 + p[0] * w, y0 + p[1] * h)
    sh, cur = page.new_shape(), TICK[0]
    for c, e in TICK[1:]:
        if c is None: sh.draw_line(P(cur), P(e))
        else:
            c1 = (cur[0] + 2 / 3 * (c[0] - cur[0]), cur[1] + 2 / 3 * (c[1] - cur[1]))
            c2 = (e[0] + 2 / 3 * (c[0] - e[0]), e[1] + 2 / 3 * (c[1] - e[1]))
            sh.draw_bezier(P(cur), P(c1), P(c2), P(e))
        cur = e
    sh.finish(color=None, fill=(0, 0, 0), closePath=True); sh.commit()

SPECIAL = "<p>SPECIAL CONTAINER</p><p>.......DG..........OP..........FR</p>"


# ---------- LCL contact box (user's stamps, input sample สถานทีติดต่อ.pdf, 2026-11-19) ----------
# Chosen by the STATUS (LCL(AGENT) = แรงงานเรือ, LCL(CNEE) = แรงงานลูกค้า) and the Port of discharge
# (UTCT / LAEM CHABANG / BANGKOK). Drawn as a blue box in the goods area, just above the status line.
CONTACTS = {
    ("BKK", "AGENT"): ["LCL ขนส่งหน้าตู้แรงงานเรือ (BKK)", "ติดต่อเจ้าหน้าที่ประจำท่าเรือ",
                       "ล่วงหน้าก่อนเปิดตู้ 1 วัน เพื่อเตรียมเครื่องมือ",
                       "ติดต่อคุณตั้ม 090-4591899,", "คุณกระถิน 084-3179294", "คุณเอก 088-9164711",
                       "", "หมายเหตุ : แจ้งก่อน 12.00 น."],
    ("BKK", "CNEE"): ["LCL ขนส่งหน้าตู้แรงงานลูกค้า (BKK)", "หลังจากเปิดตู้นำสินค้าออกเรียบร้อยแล้ว",
                      "กรุณานำสำเนาใบ WHARF ติดต่อ", "คุณเอก 088-9164711", "เพื่อหยุดค่าภาระ DEMMURAGE"],
    ("LCB", "AGENT"): ["LCL", "<u>ขนส่งหน้าตู้แรงงานเรือ (LCB)</u>", "ติดต่อเทอร์มินอล",
                       "ล่วงหน้าก่อนเปิดตู้ 1 วัน เพื่อเตรียมเครื่องมือ", "หมายเหตุ : แจ้งก่อน 12.00 น."],
    # Place of delivery LAT KRABANG (user, 2026-11-19): the LCB text with (LKR)
    ("LKR", "AGENT"): ["LCL", "<u>ขนส่งหน้าตู้แรงงานเรือ (LKR)</u>", "ติดต่อเทอร์มินอล",
                       "ล่วงหน้าก่อนเปิดตู้ 1 วัน เพื่อเตรียมเครื่องมือ", "หมายเหตุ : แจ้งก่อน 12.00 น."],
    ("UCTC", "AGENT"): ["LCL ขนส่งหน้าตู้แรงงานเรือ (UCTC)", "ติดต่อเจ้าหน้าที่ประจำท่าเรือ",
                        "ล่วงหน้าก่อนเปิดตู้ 1 วัน เพื่อเตรียมเครื่องมือ", "หมายเหตุ : แจ้งก่อน 12.00 น."],
}
BLUE = (0.04, 0.16, 0.66)
# bigger and bold so it prints clearly (user, 2026-11-19): Tahoma Bold 10pt, box 256 pt wide (x 170-426)
BOX_X0, BOX_X1, BOX_LH = 45, 300, 13.6   # under the DEM note, left of the signature line
arch.add((open("C:/Windows/Fonts/tahomabd.ttf", "rb").read(), "tahomabd.ttf"))
CSS_BOX = ("@font-face{font-family:tah;src:url(tahomabd.ttf);font-weight:bold;} "
           "p{font-family:tah;font-weight:bold;font-size:10pt;margin:0;line-height:1.36;text-align:center;color:#0a2aa8;} u{text-decoration:underline;}")
RE_LCL = re.compile(r"LCL\s*\(?\s*(AGENT|CNEE)\b\s*\)?")   # brackets optional: "LCL AGENT" too

def value_under(lines, label):
    lab = next((l for l in lines if re.search(label, l["s"], re.I)), None)
    if not lab: return ""
    return next((l["s"] for l in sorted(lines, key=lambda l: l["y0"])
                 if l["y0"] > lab["y0"] + 2 and l["y0"] < lab["y1"] + 22 and lab["x0"] - 20 < l["x0"] < lab["x0"] + 120), "")

def port_of_discharge(lines):
    dlv = value_under(lines, r"Place\s*of\s*delivery")
    if re.search(r"LAT\s*KRABANG", dlv): return "LKR", dlv      # Place of delivery LAT KRABANG wins
    # SHED NO. (0113) UNITHAI CONTAINER TERMINAL (UTCT) -> UCTC, even when Port of discharge says BANGKOK (user, 2026-12-04)
    shed = next((l["s"] for l in lines if re.search(r"SHED\s*NO", l["s"])), "")
    if re.search(r"\(0113\)|UNITHAI|UTCT|UCTC", shed): return "UCTC", shed
    val = value_under(lines, r"Port\s*of\s*discharge")
    port = ("UCTC" if re.search(r"UTCT|UCTC|UNITHAI", val) else "LCB" if re.search(r"LAEM", val)
            else "BKK" if re.search(r"BANGKOK", val) else "")
    return port, val

def contact_pick(lines, text):
    """(body, label) for an LCL D/O, (None, warning) when there is no text for it, (None, '') when not LCL."""
    m = RE_LCL.search(text.replace("\n", " "))
    if not m: return None, ""
    who = m.group(1)
    port, val = port_of_discharge(lines)
    body = CONTACTS.get((port, who))
    if port == "UCTC" and who == "CNEE":   # UNITHAI has no LCL(CNEE): the status is wrong (user, 2026-12-04)
        return None, f"  ** STATUS ผิด: UNITHAI (UTCT) ไม่มี LCL(CNEE) — แก้ STATUS ใน D/O ({val}) **"
    if not body:
        return None, f"  ** ไม่มีข้อความติดต่อสำหรับ LCL({who}) ท่า {val or '?'} **"
    return body, f" | ติดต่อ LCL({who}) {port}"

def free_area(lines):
    """Bottom-left space of the D/O for the notes: from under the disclaimer to above the office address."""
    top = max((l["y1"] for l in lines if re.search(r"Carrier\s*shall|responsible\s*for\s*any", l["s"])), default=676)
    bottom = min((l["y0"] for l in lines if re.search(r"U-?Chuliang|Rama\s*4", l["s"]) and l["y0"] > top), default=795)
    return top + 9, bottom - 3

def contact_box(page, lines, body, y0, y1):
    """The box under the DEM note (user, 2026-11-19), shrunk to fit between y0 and y1."""
    n = sum(.5 if not t else 1 for t in body)
    lh = max(9.5, min(BOX_LH, (y1 - y0 - 7) / n))
    fs = round(min(10, lh / 1.3), 2)
    r = pymupdf.Rect(BOX_X0, y0, BOX_X1, y0 + 7 + lh * n)
    page.draw_rect(r, color=BLUE, width=1.5)
    css = CSS_BOX.replace("font-size:10pt", f"font-size:{fs}pt").replace("line-height:1.36", f"line-height:{lh / fs:.3f}")
    html = "".join(f"<p>{t}</p>" if t else f'<p style="line-height:{lh / 2 / fs:.3f}">&nbsp;</p>' for t in body)
    page.insert_htmlbox(r + (3, 3, -3, 0), html, css=css, archive=arch, scale_low=0.6)
    hit = [l["s"] for l in lines if r.x0 - 5 < l["x0"] < r.x1 and l["y1"] > r.y0 + 1 and l["y0"] < r.y1 - 1]
    return f"  ** ทับข้อความ: {hit[0][:30]} **" if hit else ""

MARK = "DO-DEM-FILLED"
# pages we already filled: the marker, or (older outputs) the old stamp / Thai note text
DONE = re.compile(r"DO-DEM-FILLED|CERTIFIED\s*TRUE\s*&\s*CORRECT\s*COPY|เริ่มเก็บค่า")
CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")   # some re-saved PDFs write their spaces as control characters
RE_BL = re.compile(r"HASL\w+")
RE_STATUS = re.compile(r"\b(CY|CFS)\s*/\s*(CY|CFS)\b")
RE_CNTR = re.compile(r"\b[A-Z]{3}[UJZ]\d{7}\b")

# ---------- read every page: what it is, its B/L, its text lines ----------
def covers_of(src):
    """Cover-ups the web page made when correcting a ใบเปิดตู้ (PDF Keywords DOCOVERS:<json>, PDF units)."""
    m = re.search(r"DOCOVERS:(\[.*\])", src.metadata.get("keywords") or "")
    try: return json.loads(m.group(1)) if m else []
    except ValueError: return []

def lines_of(page, covers):
    """Text lines (top-down coords). Text under a web cover-up is dropped and its new value put back."""
    H, out = page.rect.height, []
    for c in covers:
        if c.get("v"): out.append({"x0": c["x"], "y0": H - c["y"] - c["h"], "y1": H - c["y"], "s": c["v"]})
    for b in page.get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            spans = [sp for sp in l["spans"] if not any(
                c["x"] - 1 <= sp["origin"][0] < c["x"] + c["w"] - 1 and abs((H - c["y"]) - sp["origin"][1]) < c["h"] * 0.6 for c in covers)]
            s = CTRL.sub(" ", "".join(sp["text"] for sp in spans))
            s = re.sub(r"\s+", " ", s).strip()
            if s:
                out.append({"x0": spans[0]["bbox"][0], "y0": l["bbox"][1], "y1": l["bbox"][3], "s": s})
    return out

doc = pymupdf.open()
info, last_bl = [], "?"
for path in SRCS:
    src = pymupdf.open(path)
    covers = covers_of(src)
    for pi, pg in enumerate(src):
        text = CTRL.sub(" ", pg.get_text())
        # a scanned ATTACHED sheet may carry its B/L no. only in a typed comment box (FreeText annotation); its
        # box can be too small to show it all, so read the comment itself (same as do.html, user 2026-12-01)
        for a in pg.annots():
            if (a.info.get("content") or "").strip(): text += "\n" + CTRL.sub(" ", a.info["content"])
        for c in covers:
            if c["pi"] == pi and c.get("v"): text += "\n" + c["v"]
        kind = ("do" if re.search(r"CARGO\s*DELIVERY\s*ORDER", text)
                else "rider" if re.search(r"=\s*ATTACHED\s*RIDER\s*=", text)
                else "open1" if "เปิดตู้คอนเทนเนอร์" in text
                else "open2" if "อารักขาของศุลกากร" in text
                else "sheet")
        m = RE_BL.search(text)
        # an ATTACHED sheet saved as a picture (Attached.html SAVE PDF, "Attached HASLS21261200433.pdf") has no text:
        # its B/L no. is only in the file name (user, 2026-12-11)
        fm = RE_BL.search(os.path.basename(path).upper())
        # B/L: in the page -> else the page before it in the same file (คำร้อง page 2, page 2 of a long ATTACHED)
        # -> else the file name (picture-only first page) -> else the page before it
        bl = m.group() if m else last_bl if pi > 0 else fm.group() if fm else last_bl
        last_bl = bl
        info.append({"kind": kind, "bl": bl, "text": text, "file": os.path.basename(path), "own_bl": bool(m),
                     "lines": lines_of(pg, [c for c in covers if c["pi"] == pi])})
    doc.insert_pdf(src)

# A CFS D/O is 'split' when it is a house B/L (...A, ...B) or has house B/Ls in this job.
# Only split CFS sets go without DEM; a single (not split) CFS D/O is filled like CY.
ALL_BLS = {p["bl"] for p in info if p["kind"] == "do"}
def is_split(bl):
    return bl[-1].isalpha() or any(b != bl and b[:-1] == bl and b[-1].isalpha() for b in ALL_BLS)


# ---------- "n/N PARTS" (user, 2026-11-19, example DO_EXP.pdf) ----------
# CY D/Os (status .../CY) that share a container no. are parts of one container: each gets "n/N PARTS"
# in black above the status line, numbered in B/L order (master, A, B, ...).
def part_groups():
    bls = {}
    for i, q in enumerate(info):
        st = RE_STATUS.search(q["text"])
        if q["kind"] != "do" or not st or st.group(2) != "CY" or q["bl"] in bls: continue
        c = set(RE_CNTR.findall(q["text"]))
        j = i + 1
        while j < len(info) and info[j]["kind"] == "rider":
            c |= set(RE_CNTR.findall(info[j]["text"])); j += 1
        bls[q["bl"]] = (i, c)
    groups = []
    for bl, (i, c) in bls.items():
        hit = [g for g in groups if g[0] & c]
        g = (set(c), [bl])
        for h in hit:
            g[0].update(h[0]); g[1].extend(h[1]); groups.remove(h)
        groups.append(g)
    out = {}
    for _, members in groups:
        if len(members) > 1:
            for k, bl in enumerate(sorted(members), 1):
                out[bls[bl][0]] = (k, len(members))
    return out
PARTS = part_groups()

def parts_mark(page, lines, idx):
    if idx not in PARTS: return ""
    k, n = PARTS[idx]
    s = f"{k}/{n} PARTS"
    st = next((l for l in lines if RE_STATUS.search(l["s"])), None)
    base = (st["y0"] - 6) if st else 583
    # same letters as the DEM note (Angsana New Bold 16pt, user 2026-11-19), right edge at the measurement line
    page.insert_font(fontname="angb", fontbuffer=ANG)
    w = ANG_FONT.text_length(s, fontsize=16)
    page.insert_text((494 - w, base), s, fontname="angb", fontsize=16, color=(0, 0, 0))
    return f" | {s}"

# ---------- package count repeated in the description (user, 2026-11-25) ----------
# "15 METAL BOXES" under No of pkgs and "(15 METAL BOXES)" as a whole line of the description of goods:
# that description line is removed from the D/O (same number and same kind of package; BOX = BOXES,
# CTN = CARTON, PKG = PACKAGE ...; WOODEN CASE is not CASE). Text inside a longer line is left alone.
RE_PKG = re.compile(r"^\(?\s*(\d[\d,]*)\s+([A-Z][A-Z .]*?)\s*\)?\.?$")
UNIT = {"CTN": "CARTON", "PKG": "PACKAGE", "PLT": "PALLET", "PC": "PIECE", "PCE": "PIECE"}
def unit_key(u):
    s = re.sub(r"[^A-Z]", "", u.upper())
    s = re.sub(r"(X|CH|SH|SS)ES$", r"\1", s)
    s = re.sub(r"S$", "", s)
    return UNIT.get(s, s)
def pkg_key(s):
    m = RE_PKG.match(s.strip())
    return (m.group(1).replace(",", ""), unit_key(m.group(2))) if m else None
def dup_pkgs(page):
    lab = page.search_for("No of containers"); kind = page.search_for("Kind of packages")
    if not lab or not kind: return []
    lab, kind = lab[0], kind[0]
    L = []
    for b in page.get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            s = re.sub(r"\s+", " ", CTRL.sub(" ", "".join(sp["text"] for sp in l["spans"]))).strip()
            if s: L.append((pymupdf.Rect(l["bbox"]), s))
    pk = next(((r, s) for r, s in sorted(L, key=lambda t: t[0].y0)
               if lab.y1 < r.y0 < lab.y1 + 40 and lab.x0 - 10 < r.x0 and r.x1 < kind.x0 + 2 and pkg_key(s)), None)
    if not pk: return []
    want = pkg_key(pk[1])
    return [(r, s) for r, s in L if r.y0 > pk[0].y0 and abs(r.x0 - kind.x0) < 4 and pkg_key(s) == want]

# ---------- fill the D/O pages ----------
RWARN = {}   # B/L -> reefer size without TEMP
BLOCK = {}   # B/L -> its Measurement, for CFS D/Os with Measurement 0 (left out of both output files)
report, pages = [], []          # pages: (attached, cfs, master B/L) per page, for the print x2 file
for page in doc:
    p = info[page.number]
    text, bl, kind0 = p["text"], p["bl"], p["kind"]
    master = bl[:-1] if bl[-1].isalpha() else bl
    if kind0 in ("sheet", "open1", "open2"):   # ATTACHED sheet, ใบเปิดตู้, คำร้อง: never filled
        pages.append((True, pages[-1][1] if pages else False, master))
        report.append([page.number, bl, {"sheet": "ATTACHED SHEET", "open1": "ใบเปิดตู้", "open2": "คำร้อง"}[kind0] + f" ({p['file']})"])
        continue
    rider = kind0 == "rider"
    status = RE_STATUS.search(text)
    cfs = (pages[-1][1] if pages else False) if rider else bool(status and status.group(2) == "CFS")
    pages.append((rider, cfs, master))
    # old web stamps (pdf-lib embedPdf XObjects, always named EmbeddedPdfPage-<n>): blank them out
    old = [x[0] for x in page.get_xobjects() if x[1].startswith("EmbeddedPdfPage-")]
    for xref in old:
        doc.update_stream(xref, b" ")
    unstamped = " · ลบตรายางเก่าออกแล้ว" if old else ""
    if DONE.search(text):             # a DO-DEM output fed back in: never note twice
        report.append([page.number, bl, "เติมไว้แล้ว (ข้าม)" + unstamped]); continue
    page.insert_text((1, 3), MARK, fontsize=1, render_mode=3)   # invisible "already filled" marker
    if rider:                         # ATTACHED RIDER pages are left as they are
        report.append([page.number, bl, "ATTACHED RIDER (ไม่เติม)" + unstamped]); continue
    if page.first_annot:
        report.append([page.number, bl, "มีข้อความอยู่แล้ว (ข้าม)"]); continue
    dups = dup_pkgs(page)
    for r, _ in dups:
        page.add_redact_annot(r + (-0.5, 0.5, 0.5, -0.5), fill=(1, 1, 1))
    if dups:
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
    cut = "".join(f" | ตัด {s} (ซ้ำกับ No of pkgs)" for _, s in dups)
    # house B/L (HASL...A, B, ...) not in CHECK DEM -> use its master B/L
    row = rows.get(bl) or (rows.get(bl[:-1]) if bl[-1].isalpha() else None)
    rec0, dem = row if row else (None, None)
    dem_s = fmt(dem) if isinstance(dem, datetime.datetime) else None
    # DG / ISO TANK details may be only on the D/O's ATTACHED RIDER pages (user, 2026-12-04: HASLK01261102337,
    # CLASS 3 / UN 1120 on the rider): look at those too
    full = text
    j = page.number + 1
    while j < len(info) and info[j]["kind"] == "rider":
        full += "\n" + info[j]["text"]; j += 1
    dg = bool(re.search(r"\bUN\s*(NO\.?)?\s*:?\s*\d{4}\b|\bCL(ASS)?\s*:?\s*(1\.[1-6]|2\.[1-3]|4\.[1-3]|5\.[12]|6\.[12]|[1-9])(?!\d|\.\d)", full))
    # reefer = reefer container size (20RF / 40RH / R40H ...) AND TEMP, always both (user, 2026-12-11).
    # Reefer size without TEMP -> the D/O is wrong: warn, no power-charge line. TEMP without a reefer size
    # (e.g. 40HC "HIGH TEMP. TYPE" goods) -> simply not reefer, no warning (user, 2026-12-11).
    # The size is read in the Container No. column first = the word right before each container no.
    # (20' / 40H / 20RF / R40H GCXU6010760), user 2026-12-11; whole-text pattern only when the column has no size
    sizes = []
    for k in range(page.number, j):
        ws = doc[k].get_text("words")
        sizes += [ws[i - 1][4] for i, w in enumerate(ws) if i and re.fullmatch(r"[A-Z]{4}\d{7}", w[4])
                  and abs(ws[i - 1][3] - w[3]) < 2 and 0 < w[0] - ws[i - 1][2] < 25 and re.fullmatch(r"R?\d\d[A-Z0-9']*|FR\w*", ws[i - 1][4])]
    rcode = next((x for x in sizes if re.fullmatch(r"R(20|40|45)[A-Z0-9]*|(20|22|40|42|45)R[A-Z0-9]*", x)), None)
    rsize = (re.search(re.escape(rcode), rcode) if rcode else None) if sizes else re.search(r"\b(20|40|45)R[FH]\w*|\bR(20|40|45)[FH]\b", full)
    # TEMP = the word TEMP or a set temperature ("SET AT -18 DEGREES CELSIUS", "+5'C")
    rtemp = re.search(r"\bTEMP(ERATURE)?\b.{0,25}|[-+]?\d+(\.\d+)?\s*(°\s*C|'\s*C\b|DEG(REE)?S?\s*(C\b|CEL[CS]IUS))", full, re.I)   # "Temp 15.0" too (user, 2026-12-17)
    reefer = bool(rsize and rtemp)
    # FLAT RACK: size 20FR / 40FR / FR under Container No. = special container: SPECIAL CONTAINER with FR ticked
    # (user, 2026-12-17, do_fr.pdf)
    fr = any(re.fullmatch(r"\d\dFR\w*|FR\w*", x) for x in sizes) if sizes else bool(re.search(r"\b(20|40|45)FR\b", full))
    rwarn = f"  ** เอกสารไม่ครบ: มีขนาดตู้เย็น {rsize.group()} แต่ไม่มี TEMP -> ไม่ใส่ค่าไฟ ตรวจ D/O **" if rsize and not rtemp else ""
    if rwarn: RWARN[bl] = rwarn.strip(" *")
    tank = bool(re.search(r"ISO\s*TANK|\b\d\dTK\b", full))
    no_dem = cfs and is_split(bl)
    # CFS D/O (CY/CFS, CFS/CFS) must have a Measurement: 0 (or none) -> not printed until the D/O is fixed (user, 2026-11-25)
    cbm = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*CBM", text)
    if cfs and (not cbm or float(cbm.group(1).replace(",", "")) == 0):
        BLOCK[bl] = cbm.group(0) if cbm else "ไม่มีค่า"
    dem_p = "" if no_dem else f"<p>เริ่มเก็บค่า DEM. วันที่.&nbsp; <u>{dem_s}&nbsp;</u></p>" if dem_s else ""
    if tank and dg:
        kind, parts = "ISO TANK+DG", [(700, SPECIAL)]
    elif reefer:
        rec = rec0 if isinstance(rec0, datetime.datetime) else (ata + datetime.timedelta(days=3) if ata else None)
        kind = "REEFER"
        parts = [(704, f"<p>เริ่มเก็บค่าไฟวันที่ &nbsp;<u>&nbsp;{fmt(rec)}&nbsp;</u></p>" if rec else ""), (740, dem_p)]
        if dg: kind, parts = "REEFER+DG", [(684, SPECIAL)] + [(y + 20, h) for y, h in parts]
    elif dg or fr:
        kind, parts = "DG+FR" if dg and fr else "DG" if dg else "FR", [(690, SPECIAL), (760, dem_p)]
    else:
        kind, parts = "ทั่วไป", [(728, dem_p)]
    if no_dem:
        kind += " (" + status.group(0).replace(" ", "") + " SPLIT ไม่เติม DEM)"
    elif cfs:
        kind += " (" + status.group(0).replace(" ", "") + " เดี่ยว เติมเหมือน CY)"
        if not dem_s: kind += "  ** ไม่มีวันที่ DEM ใน CHECK DEM **"
    elif not dem_s and not (tank and dg):
        kind += "  ** ไม่มีวันที่ DEM ใน CHECK DEM **"
    kind += rwarn
    body, box = contact_pick(p["lines"], text)
    if body:   # LCL contact box goes under the DEM note: move the notes up to just under the disclaimer
        top, limit = free_area(p["lines"])
        dy = top - parts[0][0]
        parts = [(y + dy, h) for y, h in parts]
        filled = [(y, h) for y, h in parts if h]
        y0 = (filled[-1][0] + 16.8 * filled[-1][1].count("<p>") + 3) if filled else top
        box += contact_box(page, p["lines"], body, y0, limit)
    box += parts_mark(page, p["lines"], page.number)
    for y, html in parts:
        if html:
            rect = pymupdf.Rect(45, y, 300, y + 45)
            page.insert_htmlbox(rect, html, css=CSS, archive=arch, scale_low=1)
            # tick over the dots right before DG (DG cargo) and before FR (flat rack) (user, 2026-12-17)
            for word, on in (("DG", dg), ("FR", fr)):
                f = page.search_for(word, clip=rect) if on and html == SPECIAL else []
                if f:
                    r = f[-1]; h = r.height
                    draw_tick(page, r.x0 - 1.08 * h, r.y0 - 0.03 * h, 1.05 * h, 0.93 * h)
    report.append([page.number, bl, kind + " | " + " / ".join(re.sub(r"<[^>]+>|&nbsp;", " ", h).strip() for _, h in parts if h) + box + cut])

# ---------- merge order: per D/O B/L -> D/O (+ rider) -> ATTACHED -> ใบเปิดตู้ / คำร้อง ----------
order, used, dropped = [], set(), []
def put(i):
    if i not in used: used.add(i); order.append(i)
# D/Os with status CY or LCL that share a container no. are put next to each other, in B/L order
# (user, 2026-11-24: HASLC01261022218 + HASLC01261106386, both HLHU8422420), so they print together.
def share_groups():
    bls = {}
    for i, q in enumerate(info):
        if q["kind"] != "do" or q["bl"] in bls: continue
        st = RE_STATUS.search(q["text"])
        if not (st.group(2) == "CY" if st else re.search(r"\bLCL\b", q["text"])): continue
        c = set(RE_CNTR.findall(q["text"]))
        j = i + 1
        while j < len(info) and info[j]["kind"] == "rider":
            c |= set(RE_CNTR.findall(info[j]["text"])); j += 1
        bls[q["bl"]] = (i, c)
    groups = []
    for bl, (i, c) in bls.items():
        hit = [g for g in groups if g[0] & c]
        g = (set(c), [bl])
        for h in hit:
            g[0].update(h[0]); g[1].extend(h[1]); groups.remove(h)
        groups.append(g)
    out = {}
    for _, members in groups:
        if len(members) > 1:
            idx = [bls[b][0] for b in sorted(members)]
            for k in idx: out[k] = idx
    return out
SHARE = share_groups()
moved = []
def put_set(i):
    p = info[i]
    if i in used: return
    put(i)
    j = i + 1
    while j < len(info) and info[j]["kind"] == "rider": put(j); j += 1
    # ATTACHED sheets right after the D/O, one copy of each (identical pages are dropped), in the order
    # of the user's example (C:\EDI\DO_DEM.pdf): the sheet with the B/L no. (UTCT form) -> the sheet
    # without a B/L no. -> the DEPOT sheet.
    seen = set()
    sheets = [k for k, q in enumerate(info) if q["kind"] == "sheet" and q["bl"] == p["bl"]]
    # The ATTACHED sheets themselves (description / shipping marks) always come first, then the ใบเปิด sheets
    # (user, 2026-12-04): UTCT form with the B/L no. -> UTCT form without it -> DEPOT. Not by file order.
    # ใบเปิด forms: the terminal form "HEUNG A LINE ... C/O HEUNG A LINE" (UTCT, Unithai ...) and the DEPOT form
    # (DEPOT, or the page starts with the B/L no.) (user, 2026-12-17: Unithai forms)
    def rank(k):
        t = info[k]["text"]
        if re.search(r"ATTACHED", t): return 0
        if re.search(r"DEPOT", t) or re.match(r"\s*HASL\w+\s*\n", t): return 3
        if re.search(r"C/O\s+HEUNG\s*A\s+LINE|\bUTCT\b", t): return 1 if info[k]["own_bl"] else 2
        return 0
    for k in sorted(sheets, key=lambda k: (rank(k), k)):
        key = re.sub(r"\s+", " ", info[k]["text"]).strip()
        if key and key in seen: dropped.append(k); used.add(k); continue   # picture-only pages (no text) are never duplicates
        seen.add(key); put(k)
    for k, q in enumerate(info):
        if q["kind"] in ("open1", "open2") and q["bl"] == p["bl"]: put(k)
for i, p in enumerate(info):
    if p["kind"] != "do" or i in used: continue
    g = SHARE.get(i)
    if g and any(info[k]["kind"] == "do" and k not in g for k in range(min(g), max(g))):   # report only sets that were apart
        moved.append([info[k]["bl"] for k in g])
    for k in SHARE.get(i, [i]): put_set(k)
for i in range(len(info)): put(i)
order = [i for i in order if info[i]["bl"] not in BLOCK]   # Measurement 0 CFS D/Os: not printed
doc.select(order)
pages = [pages[i] for i in order]
report = [report[i] for i in order]

def print_order(pages):
    """x2 for printing. A B/L = its page plus its ATTACHED RIDER / ATTACHED / ใบเปิดตู้ pages.
    Single B/L: twice in a row (1,1,2,2). Split D/Os (master + house B/Ls ...A, ...B), CFS or CY: the whole
    set twice as separate sets (M,A,B,M,A,B) (CY too: user, 2026-12-11, do_adidas.pdf)."""
    bls = []
    for i, (attached, cfs, master) in enumerate(pages):
        if attached and bls: bls[-1][2].append(i)
        else: bls.append((cfs, master, [i]))
    order, k = [], 0
    while k < len(bls):
        cfs, master, idx = bls[k]
        group = []
        while k < len(bls) and bls[k][1] == master:
            group += bls[k][2]; k += 1
        order += group + group
    return order

# ---------- ใบเปิดตู้ / คำร้อง vs D/O ----------
def under(lines, label, drop, width):
    lab = next((l for l in lines if re.search(label, l["s"], re.I)), None)
    if not lab: return ""
    got = [l for l in lines if 4 < l["y0"] - lab["y0"] < drop and lab["x0"] - 3 <= l["x0"] < lab["x0"] + width]
    return " ".join(l["s"] for l in sorted(got, key=lambda l: l["y0"]))

def norm(s): return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())
MON3 = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
def ymd(s):
    m = re.search(r"(\d{4})\.(\d{1,2})\.(\d{1,2})", str(s))
    if m: return f"{m[1]}-{int(m[2]):02}-{int(m[3]):02}"
    m = re.search(r"(\d{1,2})[-\s]([A-Za-z]{3})[-\s](\d{2,4})", str(s))
    if m and m[2].upper() in MON3:
        y = "20" + m[3] if len(m[3]) == 2 else m[3]
        return f"{y}-{MON3.index(m[2].upper()) + 1:02}-{int(m[1]):02}"
    return ""

def same(key, d, f):
    if key == "date": return bool(ymd(d)) and ymd(d) == ymd(f)
    if key == "vessel": return norm(re.sub(r"\bV\s*\.\s*(?=\w)", "", d)) == norm(re.sub(r"\bV\s*\.\s*(?=\w)", "", f))
    if key == "cntr": return sorted(d.split(", ")) == sorted(f.split(", "))
    if key == "status":   # FCL = CY/CY or CFS/CY, CFS = เปิดตู้, LCL = ขนส่ง
        k = (re.search(r"\b(FCL|LCL|CFS)\b", f) or [None, None])[1]
        if d.endswith("/CY"): return k == "FCL"
        if d.endswith("CFS"): return k in ("CFS", "LCL")
        if "LCL" in d: return k == "LCL"
        return False
    if key == "cnee":   # the D/O box may go on with an address: a full company name on the form that starts it is fine
        return norm(d) == norm(f) or (bool(RE_COMPANY_END.search(f)) and norm(d).startswith(norm(f)))
    return norm(d) == norm(f)
RE_COMPANY_END = re.compile(r"(CO\.?\s*,?\s*LTD\.?|LIMITED|LTD\.?|INC\.?|CORP(ORATION)?\.?|COMPANY|PCL\.?|PLC\.?)\s*$", re.I)

def check_forms(date_fixes=None):
    out = []
    for di, d in enumerate(info):
        if d["kind"] != "do": continue
        forms_i = [k for k, p in enumerate(info) if p["kind"] in ("open1", "open2") and p["bl"] == d["bl"]]
        forms = [info[k] for k in forms_i]
        if not forms: continue
        # containers can be listed on the D/O's ATTACHED RIDER pages ("AS PER ATTACHED RIDER")
        rider_text, j = "", di + 1
        while j < len(info) and info[j]["kind"] == "rider": rider_text += "\n" + info[j]["text"]; j += 1
        st = RE_STATUS.search(d["text"])
        lcl = re.search(r"\bLCL\s*(\(\s*\w+\s*\))?", d["text"])
        dof = {"vessel": under(d["lines"], r"^Ocean\s*Vessel", 20, 150),
               "date": (re.search(r"Arrival\s*Date\s*:?\s*(\d{4}\.\d{1,2}\.\d{1,2})", d["text"]) or [None, ""])[1],
               "cntr": ", ".join(dict.fromkeys(RE_CNTR.findall(d["text"] + rider_text))),
               "cnee": under(d["lines"], r"^Consignee$", 60, 250),
               "bl": d["bl"],
               "status": st.group(0).replace(" ", "") if st else (re.sub(r"\s", "", lcl.group()) if lcl else "")}
        rows_ = []
        for key, label in [("vessel", "ชื่อเรือ"), ("date", "วันที่เรือเข้า"), ("cntr", "CNTR"), ("cnee", "CNEE"), ("bl", "B/L NO."), ("status", "STATUS")]:
            cells = []
            for fk, f in zip(forms_i, forms):
                L = f["lines"]
                if key == "vessel":
                    v = next((m.group().strip() for l in L for m in [re.search(r"[A-Z][A-Z0-9.&\- ]*?\s+V\s*\.\s*[A-Z0-9]+", l["s"])] if m), None)
                elif key == "date":
                    v = next((m.group() for l in L for m in [re.search(r"\b\d{1,2}[-\s][A-Za-z]{3}[-\s]\d{2,4}\b", l["s"])] if m), None)
                elif key == "cntr":
                    v = ", ".join(dict.fromkeys(RE_CNTR.findall(f["text"]))) or None
                elif key == "cnee":
                    lab = next((l for l in L if re.fullmatch(r"CNEE:?", l["s"])), None)
                    c = sorted([l for l in L if lab and 4 < l["y0"] - lab["y0"] < 30 and abs(l["x0"] - lab["x0"]) < 20], key=lambda l: l["y0"])
                    c = c[0] if c else next((l for l in L if norm(l["s"]) == norm(dof["cnee"])), None) or \
                        next((l for l in L if re.search(r"CO\.?,?\s*LTD|LIMITED|COMPANY", l["s"]) and "HEUNG A LINE" not in l["s"]), None)
                    v = None
                    if c:
                        # a long consignee wraps onto the next line(s) ("THAI SAMSUNG ELECTRONICS" / "CO.,LTD."): take them all
                        parts, prev = [c["s"]], c
                        if lab:
                            for l in sorted([l for l in L if l["y0"] > c["y0"] and abs(l["x0"] - c["x0"]) < 20], key=lambda l: l["y0"]):
                                if l["y0"] - prev["y1"] > (prev["y1"] - prev["y0"]) * 0.8 or len(parts) >= 3 or re.match(r"(ONE|B/L|STATUS)\b", l["s"]):
                                    break
                                parts.append(l["s"]); prev = l
                        v = " ".join(parts)
                elif key == "bl":
                    v = next((m.group() for l in L for m in [RE_BL.search(l["s"])] if m), None)
                else:
                    v = next((m.group() for l in L for m in [re.search(r"\b(FCL|LCL|CFS)\b(\s*\([^)]*\))?", l["s"])] if m), None)
                ok = None if v is None else same(key, dof[key], v)
                if key == "date" and ok is False and date_fixes is not None and ymd(dof["date"]):
                    y, mo, dd = ymd(dof["date"]).split("-")
                    date_fixes.append((fk, v, f"{int(dd)}-{MON3[int(mo) - 1].title()}-{y[2:]}"))
                cells.append((v, ok))
            rows_.append((label, dof[key], cells))
        out.append((d["bl"], [("ใบเปิดตู้" if f["kind"] == "open1" else "คำร้อง") for f in forms], rows_))
    return out

# dates on ใบเปิดตู้ / คำร้อง always follow the D/O: wrong ones are replaced in the output, then checked again
fixes = []
checks = check_forms(fixes)
for k, old, new in fixes:
    page = doc[order.index(k)]
    rects = page.search_for(old)
    for r in rects: page.add_redact_annot(r, fill=(1, 1, 1))
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE)
    for r in rects: page.insert_text((r.x0, r.y1 - r.height * 0.22), new, fontname="helv", fontsize=r.height * 0.75)
    info[k]["text"] = info[k]["text"].replace(old, new)
    for l in info[k]["lines"]: l["s"] = l["s"].replace(old, new)
if fixes:
    checks = check_forms()

os.makedirs(os.path.dirname(OUT), exist_ok=True)
doc.save(OUT, garbage=4, deflate=True)
done = pymupdf.open(OUT)
prn = pymupdf.open()
for i in print_order(pages):
    prn.insert_pdf(done, from_page=i, to_page=i)
prn.save(OUT_PRINT, garbage=4, deflate=True)
for n, r in enumerate(report, 1): print(n, *r[1:], sep=" | ")
print(f"\nไฟล์ปริ้น x2: {os.path.basename(OUT_PRINT)} ({len(prn)} หน้า)")
for g in moved:
    print("ตู้เดียวกัน เรียงต่อกัน: " + ", ".join(g))
for b, v in RWARN.items():
    print(f"** {b} {v} **")
for b, v in BLOCK.items():
    print(f"** {b} STATUS CFS แต่ Measurement = {v} -> ไม่ใส่ในไฟล์ปริ้น แก้ D/O ก่อนแล้วทำใหม่ **")
if dropped:
    print(f"ตัด ATTACHED ที่ซ้ำกันออก {len(dropped)} หน้า (เก็บไว้หน้าละ 1)")

if fixes:
    print(f"\nแก้วันที่ใบเปิดตู้ / คำร้องตาม DO ให้อัตโนมัติแล้ว {len(fixes)} ช่อง: " + ", ".join(f"{o} -> {n}" for _, o, n in fixes))
# only the B/Ls that need fixing are listed; matching ones are just counted
need = [c for c in checks if any(cell[1] is False for _, _, cells in c[2] for cell in cells)]
bad = 0
for bl, heads, rows_ in need:
    print(f"\n=== ใบเปิดตู้ / คำร้อง ต้องแก้  B/L {bl} ===")
    print(" | ".join(["หัวข้อ", "DO"] + heads + ["ผล"]))
    for label, dv, cells in rows_:
        ok = all(c[1] is not False for c in cells)
        bad += 0 if ok else sum(1 for c in cells if c[1] is False)
        print(" | ".join([label, dv or "-"] + ["(ฟอร์มนี้ไม่มีช่องนี้)" if v is None else v for v, _ in cells] + ["ตรง" if ok else "** ไม่ตรง **"]))
if checks:
    print(f"\nตรวจใบเปิดตู้ {len(checks)} B/L: ต้องแก้ {len(need)} B/L ({bad} ช่อง), ตรงทุกหัวข้อ {len(checks) - len(need)} B/L")
if bad:
    print("!! แก้ได้บนเว็บ https://rattanao.github.io/DO/do.html (ตาราง ตรวจใบเปิดตู้)")
