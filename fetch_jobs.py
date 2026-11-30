import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

# Pesos calibrados para o perfil da Ianca K. P. de Albuquerque
WEIGHTS = {
    3: ["r", "shiny", "metabolomics", "lc-ms", "compound discoverer", "omics", "biostatistics", "fdr"],
    2: ["python", "microbiology", "antimicrobial", "antifungal", "fungal", "mycology", "git", "docker", "data integration", "bioinformatics"],
    1: ["phd", "postdoc", "postdoctoral", "linux", "workflow", "reproducible", "clinical", "digital health", "pca", "visualization"]
}

def compute_score(text):
    text_low = text.lower()
    matched = []
    raw_points = 0
    for weight, terms in WEIGHTS.items():
        for term in terms:
            pattern = r"\b" + re.escape(term) + r"\b"
            if re.search(pattern, text_low):
                matched.append(term)
                raw_points += weight
    # Normaliza contra um alvo forte de 18 pontos
    score = min(99, max(35, round((raw_points / 18) * 100)))
    return score, matched

def fetch_arbeitnow():
    jobs = []
    url = "https://www.arbeitnow.com/api/job-board-api"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "BioinfoJobRadar/1.0"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            for item in data.get("data", []):
                title = item.get("title", "")
                desc = item.get("description", "")
                loc = item.get("location", "")
                blob = f"{title} {desc} {loc}"
                if any(k in blob.lower() for k in ["bioinformatic", "metabolomic", "omics", "computational biolog", "biostatistic", "r shiny"]):
                    score, matched = compute_score(blob)
                    country = "Copenhaga (Dinamarca)" if any(c in loc.lower() for c in ["copenhagen", "denmark", "københavn"]) else ("França" if "france" in loc.lower() else f"Europa ({loc})")
                    jobs.append({
                        "title": title,
                        "org": item.get("company_name", "European Employer"),
                        "country": country,
                        "category": "postdoc" if "postdoc" in title.lower() else "omics",
                        "cv": "CV Metabolomics & R/Shiny",
                        "link": item.get("url", ""),
                        "description": re.sub("<[^<]+?>", "", desc)[:400],
                        "score": score,
                        "matched": matched,
                        "source": "Arbeitnow API"
                    })
    except Exception as e:
        print("Aviso Arbeitnow:", e)
    return jobs

def main():
    collected = fetch_arbeitnow()
    collected.sort(key=lambda x: x["score"], reverse=True)
    payload = {
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "count": len(collected),
        "jobs": collected[:30]
    }
    with open("vagas.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"Salvo vagas.json com {len(payload['jobs'])} vagas.")

if __name__ == "__main__":
    main()