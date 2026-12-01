import requests, cairosvg, io, urllib.request, numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from datetime import datetime
from zoneinfo import ZoneInfo
import os, random

# ============================================================
#  Previsão do Tempo Coopermil - Santa Rosa RS  (visual premium)
#  Dados: HG Brasil (hoje e amanhã) + Open-Meteo (dias 3 e 4)
# ============================================================

LAT     = -27.8681
LON     = -54.4789
LARGURA = 360
ALTURA  = 240
S       = 3          # desenha em 3x e reduz no final (bordas e textos mais nítidos)
HG_KEY  = "96908f4d"
HG_URL  = f"https://api.hgbrasil.com/weather?lat={LAT}&lon={LON}&key={HG_KEY}"
OM_URL  = (
    f"https://api.open-meteo.com/v1/forecast"
    f"?latitude={LAT}&longitude={LON}"
    f"&daily=temperature_2m_max,temperature_2m_min,precipitation_sum,weathercode,windspeed_10m_max"
    f"&timezone=America/Sao_Paulo&forecast_days=4"
)

# Ícones Meteocons (Bas Milius, licença MIT) - versão colorida e estática
ICON_BASE = "https://raw.githubusercontent.com/basmilius/weather-icons/dev/production/fill/svg-static/{}.svg"
# Fonte Poppins (Google Fonts, licença OFL)
FONT_BASE = "https://raw.githubusercontent.com/google/fonts/main/ofl/poppins/Poppins-{}.ttf"
LOGO_URL  = "https://raw.githubusercontent.com/gitprocessoscoopermil/previsao-tempo/main/logotipo-coopermil-jpg.jpg"

# ---------- Paleta ----------
BRANCO   = (255, 255, 255)
TEXTO2   = (196, 214, 242)
SUAVE    = (146, 166, 200)
AZUL_MIN = (125, 190, 255)
LAR_MAX  = (255, 146, 96)
AZUL_MM  = (130, 185, 255)

# Cada condição HG tem variante dia/noite explícita (não depende do condition_slug em cache)
HG_ICON_MAP = {
    "clear":   {"day": "clear-day",          "night": "clear-night"},
    "cloud":   {"day": "cloudy",             "night": "cloudy"},
    "cloudly": {"day": "partly-cloudy-day",  "night": "partly-cloudy-night"},
    "fog":     {"day": "fog",                "night": "fog"},
    "hail":    {"day": "hail",               "night": "hail"},
    "rain":    {"day": "rain",               "night": "rain"},
    "sleet":   {"day": "sleet",              "night": "sleet"},
    "snow":    {"day": "snow",               "night": "snow"},
    "storm":   {"day": "thunderstorms-rain", "night": "thunderstorms-rain"},
    "none":    {"day": "partly-cloudy-day",  "night": "partly-cloudy-night"},
}

HG_DESC_MAP = {
    "Tempo limpo":              "Tempo limpo",
    "Céu limpo":                "Céu limpo",
    "Ensolarado":               "Ensolarado",
    "Parcialmente nublado":     "Parc. Nublado",
    "Nublado":                  "Nublado",
    "Muitas nuvens":            "Muitas nuvens",
    "Encoberto":                "Encoberto",
    "Névoa":                    "Névoa",
    "Neblina":                  "Neblina",
    "Garoa":                    "Garoa",
    "Chuva fraca":              "Chuva fraca",
    "Chuva moderada":           "Chuva moderada",
    "Chuva forte":              "Chuva forte",
    "Chuva":                    "Chuva",
    "Pancadas de chuva":        "Pancadas",
    "Pancadas":                 "Pancadas",
    "Neve fraca":               "Neve fraca",
    "Neve":                     "Neve",
    "Neve forte":               "Neve forte",
    "Tempestade":               "Tempestade",
    "Tempestade com granizo":   "Granizo",
    "Trovoada":                 "Trovoada",
}

OM_ICON_MAP = {
    0: "clear-day", 1: "partly-cloudy-day", 2: "partly-cloudy-day", 3: "cloudy",
    45: "fog", 48: "fog",
    51: "drizzle", 53: "drizzle", 55: "drizzle",
    61: "rain", 63: "rain", 65: "rain",
    71: "snow", 73: "snow", 75: "snow",
    80: "partly-cloudy-day-rain", 81: "partly-cloudy-day-rain", 82: "partly-cloudy-day-rain",
    95: "thunderstorms-rain", 96: "thunderstorms-rain", 99: "thunderstorms-rain",
}

OM_DESC_MAP = {
    0: "Céu Limpo", 1: "Parc. Nublado", 2: "Parc. Nublado", 3: "Nublado",
    45: "Névoa", 48: "Névoa",
    51: "Garoa", 53: "Garoa", 55: "Garoa",
    61: "Chuva", 63: "Chuva", 65: "Chuva Forte",
    71: "Neve", 73: "Neve", 75: "Neve Forte",
    80: "Pancadas", 81: "Pancadas", 82: "Pancadas",
    95: "Tempestade", 96: "Tempestade", 99: "Tempestade",
}

# ============================================================
#  Dados
# ============================================================
def hg_icone(condition, is_dia=True):
    base = (condition or "none").replace("_day", "").replace("_night", "")
    entry = HG_ICON_MAP.get(base, HG_ICON_MAP["none"])
    return entry["day"] if is_dia else entry["night"]

def hg_desc(descricao):
    return HG_DESC_MAP.get(descricao, descricao)

def om_icone(wmo):
    return OM_ICON_MAP.get(wmo, "partly-cloudy-day")

def om_desc(wmo):
    return OM_DESC_MAP.get(wmo, "Variável")

def esta_de_dia(sunrise_str, sunset_str):
    """Compara o horário real (America/Sao_Paulo) com sunrise/sunset em HH:MM."""
    tz = ZoneInfo("America/Sao_Paulo")
    agora = datetime.now(tz).time()
    try:
        sr_t = datetime.strptime(sunrise_str, "%H:%M").time()
        ss_t = datetime.strptime(sunset_str, "%H:%M").time()
    except Exception:
        return True
    return sr_t <= agora <= ss_t

def converter_hora(hora_str):
    for fmt in ("%I:%M %p", "%I:%M%p"):
        try:
            return datetime.strptime(hora_str.strip(), fmt).strftime("%H:%M")
        except Exception:
            pass
    return hora_str

def buscar_hg():
    r = requests.get(HG_URL, timeout=15)
    r.raise_for_status()
    return r.json()["results"]

def buscar_om():
    r = requests.get(OM_URL, timeout=15)
    r.raise_for_status()
    return r.json()

def nome_dia_hg(weekday_str, i):
    if i == 0: return "Hoje"
    if i == 1: return "Amanhã"
    dias = {"Dom":"Domingo","Seg":"Segunda","Ter":"Terça",
            "Qua":"Quarta","Qui":"Quinta","Sex":"Sexta","Sáb":"Sábado"}
    return dias.get(weekday_str, weekday_str)

def nome_dia_om(date_str, i):
    if i == 0: return "Hoje"
    if i == 1: return "Amanhã"
    d = datetime.strptime(date_str, "%Y-%m-%d")
    return ["Segunda","Terça","Quarta","Quinta","Sexta","Sábado","Domingo"][d.weekday()]

# ============================================================
#  Recursos visuais (fontes, ícones, logo) com cache em /tmp
# ============================================================
def baixar(url, destino):
    if not os.path.exists(destino):
        with urllib.request.urlopen(url, timeout=20) as r:
            data = r.read()
        with open(destino, "wb") as f:
            f.write(data)
    return destino

_fontes = {}
def fonte(peso, tam):
    """peso: Regular, Medium, SemiBold, Bold. tam em px da imagem final."""
    chave = (peso, tam)
    if chave in _fontes:
        return _fontes[chave]
    px = int(round(tam * S))
    f = None
    try:
        path = baixar(FONT_BASE.format(peso), f"/tmp/Poppins-{peso}.ttf")
        f = ImageFont.truetype(path, px)
    except Exception as e:
        print(f"Fonte Poppins indisponível ({e}), usando DejaVu")
        bold = peso in ("SemiBold", "Bold", "Medium")
        for p in [f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if bold else ''}.ttf"]:
            if os.path.exists(p):
                f = ImageFont.truetype(p, px)
        if f is None:
            f = ImageFont.load_default()
    _fontes[chave] = f
    return f

def icone(nome, tam):
    """Ícone colorido Meteocons em RGBA, tam em px da imagem final."""
    px = int(round(tam * S))
    try:
        path = baixar(ICON_BASE.format(nome), f"/tmp/meteocons_{nome}.svg")
        png = cairosvg.svg2png(url=path, output_width=px, output_height=px)
        return Image.open(io.BytesIO(png)).convert("RGBA")
    except Exception as e:
        print(f"Erro ícone {nome}: {e}")
        return None

def colar(base, ic, cx, cy):
    if ic is None:
        return
    iw, ih = ic.size
    base.alpha_composite(ic, (int(cx * S - iw / 2), int(cy * S - ih / 2)))

def logo_branco(altura):
    with urllib.request.urlopen(LOGO_URL, timeout=20) as r:
        data = r.read()
    logo = Image.open(io.BytesIO(data)).convert("RGB")
    arr = np.array(logo).astype(np.float32)
    # alfa proporcional à "escuridão" do pixel -> bordas suaves, sem serrilhado
    lum = arr.mean(axis=2)
    alpha = np.clip((235 - lum) / (235 - 120), 0, 1) * 255
    out = np.zeros((arr.shape[0], arr.shape[1], 4), dtype=np.uint8)
    out[..., :3] = 255
    out[..., 3] = alpha.astype(np.uint8)
    img = Image.fromarray(out, "RGBA")
    bbox = img.getbbox()
    if bbox:
        img = img.crop(bbox)
    px = int(round(altura * S))
    return img.resize((int(img.width * px / img.height), px), Image.LANCZOS)

# ============================================================
#  Fundo atmosférico
# ============================================================
def categoria_clima(icone_nome):
    n = icone_nome
    if "thunder" in n or "rain" in n or "drizzle" in n or "hail" in n or "sleet" in n:
        return "chuva"
    if n == "clear-night" or n.endswith("-night"):
        return "noite"
    if n == "clear-day" or n == "partly-cloudy-day":
        return "sol"
    return "nublado"

def camada_blur(W, H, desenhar, raio):
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    desenhar(ImageDraw.Draw(lay))
    return lay.filter(ImageFilter.GaussianBlur(raio))

def criar_fundo(cat):
    W, H = LARGURA * S, ALTURA * S
    y = np.linspace(0, 1, H)[:, None]
    x = np.linspace(0, 1, W)[None, :]
    topo  = np.array([18, 44, 96], dtype=np.float32)
    baixo = np.array([7, 16, 40],  dtype=np.float32)
    t = np.clip(0.75 * y + 0.25 * x, 0, 1)[..., None]
    rgb = topo * (1 - t) + baixo * t
    # vinheta suave
    dx, dy = (x - 0.5) * 1.4, (y - 0.5) * 1.6
    vin = np.clip(1 - 0.22 * (dx ** 2 + dy ** 2), 0.75, 1)[..., None]
    rgb = (rgb * vin).clip(0, 255).astype(np.uint8)
    img = Image.fromarray(rgb, "RGB").convert("RGBA")

    # brilho atrás do ícone de hoje, com cor conforme o clima
    cor_glow = {"sol": (255, 186, 90, 70), "noite": (140, 150, 255, 45),
                "chuva": (90, 150, 255, 55), "nublado": (130, 170, 240, 62)}[cat]
    img.alpha_composite(camada_blur(W, H, lambda d: d.ellipse(
        [(-10) * S, (5) * S, (110) * S, (125) * S], fill=cor_glow), 34 * S))

    if cat in ("nublado", "chuva"):
        # névoa de nuvens muito sutil no topo
        def nuvens(d):
            for (cx, cy, rx, ry, a) in [(120, 10, 90, 26, 16), (250, 4, 110, 24, 12),
                                        (330, 40, 70, 22, 9), (40, 210, 90, 22, 8)]:
                d.ellipse([(cx - rx) * S, (cy - ry) * S, (cx + rx) * S, (cy + ry) * S],
                          fill=(220, 232, 255, a))
        img.alpha_composite(camada_blur(W, H, nuvens, 18 * S))

    if cat == "chuva":
        rnd = random.Random(7)
        def chuva(d):
            for _ in range(70):
                x0 = rnd.uniform(-40, LARGURA); y0 = rnd.uniform(-20, ALTURA)
                comp = rnd.uniform(10, 22)
                d.line([(x0 * S, y0 * S), ((x0 + comp * 0.28) * S, (y0 + comp) * S)],
                       fill=(190, 215, 255, rnd.randint(14, 26)), width=max(1, S // 2))
        img.alpha_composite(camada_blur(W, H, chuva, 0.6 * S))

    if cat == "noite":
        rnd = random.Random(3)
        def estrelas(d):
            for _ in range(45):
                sx, sy = rnd.uniform(0, LARGURA), rnd.uniform(0, ALTURA * 0.7)
                r = rnd.uniform(0.3, 0.8)
                d.ellipse([(sx - r) * S, (sy - r) * S, (sx + r) * S, (sy + r) * S],
                          fill=(255, 255, 255, rnd.randint(40, 120)))
        img.alpha_composite(camada_blur(W, H, estrelas, 0.4 * S))

    if cat == "sol":
        # feixe de luz quente bem discreto vindo do canto
        img.alpha_composite(camada_blur(W, H, lambda d: d.polygon(
            [(0, 0), (150 * S, 0), (40 * S, 170 * S), (0, 120 * S)],
            fill=(255, 200, 120, 14)), 22 * S))
    return img

def cartao(img, x0, y0, x1, y1, raio=10, fill_a=18, borda_a=34):
    lay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    # sombra suave
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([x0 * S, (y0 + 2) * S, x1 * S, (y1 + 3) * S],
                                         raio * S, fill=(0, 6, 20, 70))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(4 * S)))
    d.rounded_rectangle([x0 * S, y0 * S, x1 * S, y1 * S], raio * S,
                        fill=(255, 255, 255, fill_a), outline=(255, 255, 255, borda_a), width=S)
    img.alpha_composite(lay)
    # reflexo de vidro: degradê suave de cima para baixo, recortado no formato do cartão
    W, H = img.size
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rounded_rectangle([x0 * S, y0 * S, x1 * S, y1 * S], raio * S, fill=255)
    grad = np.zeros((H, W), dtype=np.float32)
    ya, yb = int(y0 * S), int(y1 * S)
    perfil = np.clip(1 - np.linspace(0, 1, yb - ya) / 0.7, 0, 1) ** 1.5 * 16
    grad[ya:yb, :] = perfil[:, None]
    alpha = (grad * (np.array(mask, dtype=np.float32) / 255)).astype(np.uint8)
    brilho = Image.new("RGBA", (W, H), (255, 255, 255, 0))
    brilho.putalpha(Image.fromarray(alpha, "L"))
    img.alpha_composite(brilho)

# ============================================================
#  Texto
# ============================================================
def txt(d, x, y, s, f, cor, anchor="la"):
    d.text((x * S, y * S), s, font=f, fill=cor, anchor=anchor)

def larg(d, s, f):
    return d.textlength(s, font=f) / S

def caber(d, s, peso, tam, largura_max, tam_min=6):
    """Diminui a fonte até o texto caber (nunca corta o texto)."""
    while tam > tam_min and larg(d, s, fonte(peso, tam)) > largura_max:
        tam -= 0.25
    return fonte(peso, tam)

def pino(d, x, y, cor):
    r = 3.0
    d.ellipse([(x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S], fill=cor)
    d.polygon([((x - r * 0.85) * S, (y + r * 0.5) * S), ((x + r * 0.85) * S, (y + r * 0.5) * S),
               (x * S, (y + r * 2.3) * S)], fill=cor)
    d.ellipse([(x - 1.1) * S, (y - 1.1) * S, (x + 1.1) * S, (y + 1.1) * S], fill=(18, 40, 88))

# ============================================================
#  Imagem
# ============================================================
def gerar_imagem(hg, om):
    forecast  = hg["forecast"]
    hoje      = forecast[0]
    condition = hg.get("condition_slug", "none_day")
    tmax0     = hoje["max"]
    tmin0     = hoje["min"]
    chuva0    = hoje.get("rain", 0) or 0
    umid      = hg.get("humidity", 0) or 0
    desc0     = hg_desc(hg.get("description", hoje.get("description", "")))
    sr        = converter_hora(hg.get("sunrise", "--:--"))
    ss        = converter_hora(hg.get("sunset",  "--:--"))
    is_dia    = esta_de_dia(sr, ss)

    # Vento de hoje: máximo do dia do Open-Meteo (o da HG é só o instantâneo)
    om_d = om["daily"]
    if "windspeed_10m_max" in om_d and len(om_d["windspeed_10m_max"]) > 0:
        vento0 = f"{round(om_d['windspeed_10m_max'][0])} km/h"
    else:
        vento0 = hg.get("wind_speedy", "0 km/h")

    ic_hoje_nome = hg_icone(condition, is_dia)
    img = criar_fundo(categoria_clima(ic_hoje_nome))
    d = ImageDraw.Draw(img)

    # ---------------- HOJE (lado esquerdo) ----------------
    pino(d, 17, 15.5, AZUL_MIN)
    txt(d, 25, 16, "Santa Rosa - RS", fonte("SemiBold", 12.5), BRANCO, "lm")

    colar(img, icone(ic_hoje_nome, 74), 44, 64)

    # temperatura principal: mínima azul / máxima laranja
    partes = [(f"{tmin0}°", AZUL_MIN), ("/", (170, 186, 214)), (f"{tmax0}°", LAR_MAX)]
    x_ini, x_lim = 84, 188
    tam = 33
    while tam > 18:
        fT = fonte("SemiBold", tam)
        if sum(larg(d, p, fT) for p, _ in partes) <= x_lim - x_ini:
            break
        tam -= 0.5
    xt = x_ini
    for p, cor in partes:
        txt(d, xt, 68, p, fT, cor, "ls")
        xt += larg(d, p, fT)
    txt(d, x_ini + 1, 82, desc0, caber(d, desc0, "Medium", 11.5, x_lim - x_ini), TEXTO2, "lm")

    # cartão de detalhes 2x2
    cx0, cy0, cx1, cy1 = 10, 100, 186, 178
    cartao(img, cx0, cy0, cx1, cy1)
    linhas = Image.new("RGBA", img.size, (0, 0, 0, 0))
    dl = ImageDraw.Draw(linhas)
    dl.line([((cx0 + 10) * S, ((cy0 + cy1) / 2) * S), ((cx1 - 10) * S, ((cy0 + cy1) / 2) * S)],
            fill=(255, 255, 255, 26), width=S)
    dl.line([(((cx0 + cx1) / 2) * S, (cy0 + 9) * S), (((cx0 + cx1) / 2) * S, (cy1 - 9) * S)],
            fill=(255, 255, 255, 26), width=S)
    img.alpha_composite(linhas)
    d = ImageDraw.Draw(img)
    detalhes = [
        ("raindrop", f"{chuva0:.0f} mm",   "Chuva"),
        ("humidity", f"{umid}%",            "Umidade"),
        ("wind",     str(vento0),           "Vento máx."),
        ("sunrise",  f"{sr}  {ss}",         "Nasc / Pôr"),
    ]
    col_x = [cx0 + 5, (cx0 + cx1) / 2 + 4]
    lin_y = [cy0 + (cy1 - cy0) * 0.25, cy0 + (cy1 - cy0) * 0.75]
    fV, fL = fonte("SemiBold", 10.5), fonte("Regular", 8)
    for k, (ic, val, lab) in enumerate(detalhes):
        x, y = col_x[k % 2], lin_y[k // 2]
        borda_dir = (cx0 + cx1) / 2 if k % 2 == 0 else cx1
        colar(img, icone(ic, 21), x + 9, y)
        fv = caber(d, val, "SemiBold", 10.5, borda_dir - 7 - (x + 21))
        txt(d, x + 21, y - 5, val, fv, BRANCO, "lm")
        txt(d, x + 21, y + 7, lab, fL, SUAVE, "lm")

    # logo Coopermil
    try:
        lg = logo_branco(19)
        img.alpha_composite(lg, (12 * S, int((ALTURA - 12) * S - lg.height)))
    except Exception as e:
        print(f"Logo erro: {e}")

    # ---------------- PRÓXIMOS DIAS (lado direito) ----------------
    dias = []
    if len(forecast) > 1:
        dd = forecast[1]
        dias.append({
            "nome":  nome_dia_hg(dd.get("weekday", ""), 1),
            "desc":  hg_desc(dd.get("description", "")),
            "tx":    dd["max"],
            "tn":    dd["min"],
            "chuva": dd.get("rain", 0) or 0,
            "icone": hg_icone(dd.get("condition", "none_day"), True),
        })
    for idx in [2, 3]:
        if idx < len(om_d["time"]):
            wmo = om_d["weathercode"][idx]
            dias.append({
                "nome":  nome_dia_om(om_d["time"][idx], idx),
                "desc":  om_desc(wmo),
                "tx":    round(om_d["temperature_2m_max"][idx]),
                "tn":    round(om_d["temperature_2m_min"][idx]),
                "chuva": (om_d.get("precipitation_sum", [0] * 4)[idx] or 0),
                "icone": om_icone(wmo),
            })

    rx0, rx1, ry0, ry1, gap = 196, 350, 10, 230, 6
    h = (ry1 - ry0 - gap * 2) / 3
    for i, dia in enumerate(dias[:3]):
        y0 = ry0 + i * (h + gap)
        y1 = y0 + h
        cartao(img, rx0, y0, rx1, y1, raio=10)
        d = ImageDraw.Draw(img)
        cy = (y0 + y1) / 2
        tem_mm = dia["chuva"] > 0
        colar(img, icone(dia["icone"], 40), rx0 + 23, cy - (5 if tem_mm else 0))
        if tem_mm:
            txt(d, rx0 + 23, cy + 15, f"{dia['chuva']:.0f} mm", fonte("Medium", 7.5), AZUL_MM, "mm")

        tx0 = rx0 + 46
        fN = fonte("SemiBold", 11)
        txt(d, tx0, cy - 6, dia["nome"], fN, BRANCO, "lm")
        # temperaturas alinhadas à direita: mínima azul, máxima laranja
        fT = fonte("SemiBold", 11.5)
        t_max = f"{dia['tx']}°"
        t_min = f"{dia['tn']}°"
        xr = rx1 - 9
        txt(d, xr, cy - 6, t_max, fT, LAR_MAX, "rm")
        txt(d, xr - larg(d, t_max, fT) - 5, cy - 6, t_min, fT, AZUL_MIN, "rm")
        txt(d, tx0, cy + 8, dia["desc"], caber(d, dia["desc"], "Regular", 8.5, rx1 - 8 - tx0), SUAVE, "lm")

    return img.convert("RGB").resize((LARGURA, ALTURA), Image.LANCZOS)

def main():
    agora_br = datetime.now(ZoneInfo("America/Sao_Paulo"))
    print(f"[DEBUG] Horário local (São Paulo): {agora_br.strftime('%Y-%m-%d %H:%M:%S')}")

    print("Buscando dados HG Brasil...")
    hg = buscar_hg()
    print(f"[DEBUG] HG condition_slug: {hg.get('condition_slug')}")
    print(f"HG - Condição: {hg.get('description')} | Temp: {hg['forecast'][0]['max']}°/{hg['forecast'][0]['min']}°")

    print("Buscando dados Open-Meteo...")
    om = buscar_om()
    print(f"OM - Dias disponíveis: {len(om['daily']['time'])}")

    print("Gerando imagem...")
    img = gerar_imagem(hg, om)
    img.save("previsao_hg.png", "PNG", optimize=True)
    print("Salvo: previsao_hg.png")

if __name__ == "__main__":
    main()
