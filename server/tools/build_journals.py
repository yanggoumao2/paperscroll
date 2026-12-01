"""Resolve the curated journal and conference list below to OpenAlex source ids -> server/paperscroll/journals.json.
Run once when the list changes:  .venv\\Scripts\\python.exe tools\\build_journals.py
Entries already in journals.json keep their ids (only new names are looked up); --all looks every journal up again.
Uses the OpenAlex key in data/config.json if there is one (about one request per journal)."""
import json
import re
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from paperscroll import config  # noqa: E402

# field (same names as the field presets in web/categories.js) -> journals, flagship first
FIELDS = {
    "综合": ["Nature", "Science", "Cell", "Proceedings of the National Academy of Sciences", "Nature Communications",
             "Science Advances"],
    "人工智能 / 机器学习": ["Nature Machine Intelligence", "IEEE Transactions on Pattern Analysis and Machine Intelligence",
                     "Journal of Machine Learning Research", "Artificial Intelligence", "International Journal of Computer Vision",
                     "Transactions on Machine Learning Research"],
    "机器人 / 控制": ["Science Robotics", "IEEE Transactions on Robotics", "The International Journal of Robotics Research",
                 "IEEE Robotics and Automation Letters", "IEEE Transactions on Automatic Control", "Automatica"],
    "计算机系统 / 软件 / 安全": ["Communications of the ACM", "IEEE Transactions on Software Engineering", "ACM Computing Surveys",
                        "IEEE Transactions on Dependable and Secure Computing", "IEEE Transactions on Parallel and Distributed Systems"],
    "理论计算机 / 算法": ["Journal of the ACM", "SIAM Journal on Computing", "IEEE Transactions on Information Theory"],
    "电子 / 信号 / 通信": ["IEEE Transactions on Signal Processing", "IEEE Journal on Selected Areas in Communications",
                    "IEEE Transactions on Wireless Communications", "IEEE Transactions on Image Processing", "Nature Electronics"],
    "数学": ["Annals of Mathematics", "Inventiones mathematicae", "Journal of the American Mathematical Society", "Acta Mathematica",
           "SIAM Review", "Mathematical Programming"],
    "统计": ["The Annals of Statistics", "Journal of the American Statistical Association",
           "Journal of the Royal Statistical Society Series B (Statistical Methodology)", "Biometrika"],
    "凝聚态 / 材料": ["Nature Materials", "Physical Review Letters", "Physical Review B", "Advanced Materials", "Nature Physics",
                 "Nature Nanotechnology"],
    "量子": ["Physical Review X", "PRX Quantum", "Quantum", "npj Quantum Information", "Nature Physics", "Physical Review Letters"],
    "高能 / 天体 / 宇宙学": ["Physical Review D", "Journal of High Energy Physics", "The Astrophysical Journal", "Nature Astronomy",
                      "Monthly Notices of the Royal Astronomical Society"],
    "应用物理 / 流体 / 光学": ["Journal of Fluid Mechanics", "Nature Photonics", "Optica", "Light Science & Applications",
                       "Physical Review Applied"],
    "生物 / 医学": ["Cell", "Nature Medicine", "New England Journal of Medicine", "The Lancet", "Nature Biotechnology", "Nature Methods",
                "Nature Genetics", "JAMA", "BMJ", "Nature Structural & Molecular Biology", "eLife", "Nucleic Acids Research"],
    "神经科学 / 认知": ["Neuron", "Nature Neuroscience", "Nature Human Behaviour", "Journal of Neuroscience",
                  "Trends in Cognitive Sciences", "Nature Reviews Neuroscience"],
    "化学": ["Journal of the American Chemical Society", "Nature Chemistry", "Angewandte Chemie International Edition", "Chemical Reviews",
           "Nature Catalysis", "Chemical Science"],
    "经济 / 金融": ["American Economic Review", "Econometrica", "The Quarterly Journal of Economics", "Journal of Political Economy",
                "The Review of Economic Studies", "The Journal of Finance", "Review of Financial Studies", "Journal of Financial Economics"],
    "地球 / 大气 / 气候": ["Nature Climate Change", "Nature Geoscience", "Geophysical Research Letters", "Journal of Climate",
                     "Earth's Future", "Bulletin of the American Meteorological Society"],
    "地理 / 遥感 / 城市": ["Annals of the American Association of Geographers", "Progress in Human Geography",
                     "Transactions of the Institute of British Geographers", "Global Environmental Change",
                     "International Journal of Geographical Information Science", "Remote Sensing of Environment",
                     "ISPRS Journal of Photogrammetry and Remote Sensing", "Landscape and Urban Planning",
                     "Computers, Environment and Urban Systems", "Applied Geography", "Journal of Geographical Sciences",
                     "IEEE Transactions on Geoscience and Remote Sensing",
                     "IEEE Journal of Selected Topics in Applied Earth Observations and Remote Sensing",
                     "IEEE Geoscience and Remote Sensing Letters"],
}
# more IEEE / ACM journals per field (CCF-A/B where ranked), looked up by name like the ones above
FIELDS["人工智能 / 机器学习"] += ["IEEE Transactions on Neural Networks and Learning Systems", "ACM Transactions on Graphics",
                            "IEEE Transactions on Knowledge and Data Engineering"]
FIELDS["机器人 / 控制"] += ["IEEE/ASME Transactions on Mechatronics", "IEEE Transactions on Automation Science and Engineering"]
FIELDS["计算机系统 / 软件 / 安全"] += ["ACM Transactions on Software Engineering and Methodology",
                              "IEEE Transactions on Information Forensics and Security", "IEEE Transactions on Computers",
                              "IEEE/ACM Transactions on Networking"]
FIELDS["电子 / 信号 / 通信"] += ["IEEE Transactions on Communications"]

# Conferences: OpenAlex names them inconsistently (one source per series, workshops and companions alongside), so
# these are fixed ids, checked by hand on 2026-12-01: the main-track series with the most papers in 2024–2025.
# Not available there with recent papers (proceedings in book series or on the organiser's site): ECCV, OSDI, NSDI,
# USENIX Security, SODA, ICSE main track.
CONFERENCES = {
    "人工智能 / 机器学习": [("S4363606243", "NeurIPS"), ("S4306419644", "ICML"), ("S4306419637", "ICLR"),
                     ("S4210191458", "AAAI"), ("S4306419999", "IJCAI"), ("S4210176548", "CVPR"), ("S4363607764", "ICCV"),
                     ("S4393915740", "ACL"), ("S4363608991", "EMNLP"), ("S4363608767", "KDD"), ("S7407088480", "WWW"),
                     ("S4363608773", "SIGIR")],
    "机器人 / 控制": [("S4210217939", "ICRA"), ("S4393918188", "IROS"), ("S4306420803", "RSS"), ("S4306506823", "CoRL"),
                 ("S4363608246", "HRI")],
    "计算机系统 / 软件 / 安全": [("S7407089168", "SOSP"), ("S4210233669", "IEEE S&P"), ("S4393917527", "CCS"),
                        ("S7407086014", "SIGCOMM"), ("S4393916863", "ISCA")],
    "理论计算机 / 算法": [("S7407087723", "STOC"), ("S4210175768", "FOCS")],
    "电子 / 信号 / 通信": [("S4363607879", "ICASSP"), ("S7407087743", "INFOCOM")],
    "地理 / 遥感 / 城市": [("S4363604196", "IGARSS")],
}


# names OpenAlex spells differently from the journal itself (search text, exact OpenAlex name)
ALIASES = {"Physical Review D": ("Physical review D", "Physical review. D/Physical review. D."),
           "Earth's Future": ("Earth Future", "Earth's Future")}


def norm(s: str) -> str:
    s = s.lower().replace("&", "and")
    s = re.sub(r"^the\s+", "", s)
    return re.sub(r"[^a-z0-9]+", "", s)


def main():
    key = (config.load().get("openalex_api_key") or "").strip()
    dest = Path(__file__).resolve().parents[1] / "paperscroll" / "journals.json"
    known = {} if "--all" in sys.argv or not dest.exists() else {norm(j["name"]): j for j in json.loads(dest.read_text("utf-8"))}
    out, seen = [], {}
    for j in known.values():   # kept as they are; fields are rebuilt below
        j = {**j, "fields": []}
        j.setdefault("type", "journal")
        out.append(j)
        seen[j["name"]] = j
    by_id = {j["id"]: j for j in out}
    for field, confs in CONFERENCES.items():
        for sid, short in confs:
            j = by_id.get(sid)
            if j is None:
                j = by_id[sid] = {"id": sid, "name": short, "issn": None, "publisher": None, "h": None, "fields": [], "type": "conference"}
                out.append(j)
                seen[short] = j
            j["fields"].append(field)
    with httpx.Client(timeout=40, headers={"User-Agent": "paperscroll/0.1 (journal list build)"}) as c:
        for field, names in FIELDS.items():
            for name in names:
                hit = seen.get(name) or next((j for j in out if norm(j["name"]) == norm(name)), None)
                if hit is not None:
                    if field not in hit["fields"]:
                        hit["fields"].append(field)
                    continue
                query, exact = ALIASES.get(name, (name, name))
                params = {"search": query, "filter": "type:journal", "per-page": 15,
                          "select": "id,display_name,issn_l,works_count,summary_stats,host_organization_name"}
                if key:
                    params["api_key"] = key
                r = c.get("https://api.openalex.org/sources", params=params)
                r.raise_for_status()
                cands = [s for s in r.json()["results"] if norm(s["display_name"]) in (norm(name), norm(exact))]
                if not cands:
                    print("NOT FOUND:", name, "| candidates:", [s["display_name"] for s in r.json()["results"][:5]])
                    continue
                s = max(cands, key=lambda s: s.get("works_count") or 0)
                item = {"id": s["id"].rsplit("/", 1)[-1], "name": name if name in ALIASES else s["display_name"], "issn": s.get("issn_l"),
                        "publisher": s.get("host_organization_name"), "h": (s.get("summary_stats") or {}).get("h_index"),
                        "fields": [field], "type": "journal"}
                seen[name] = item
                out.append(item)
                print(f"{item['id']:12} {item['name']}  (h={item['h']})")
                time.sleep(0.15)
    out = [j for j in out if j["fields"]]   # dropped from every field
    dest.write_text(json.dumps(out, ensure_ascii=False, indent=1), "utf-8")
    print(len(out), "journals ->", dest)


if __name__ == "__main__":
    main()
