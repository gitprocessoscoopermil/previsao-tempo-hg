import requests, cairosvg, io, urllib.request, numpy as np
from PIL import Image, ImageDraw, ImageFont
from datetime import datetime
from zoneinfo import ZoneInfo
import os

LAT     = -27.8681
LON     = -54.4789
LARGURA = 360
ALTURA  = 240
HG_KEY  = "96908f4d"
HG_URL  = f"https://api.hgbrasil.com/weather?lat={LAT}&lon={LON}&key={HG_KEY}"
OM_URL  = (
    f"https://api.open-meteo.com/v1/forecast"
    f"?latitude={LAT}&longitude={LON}"
    f"&daily=temperature_2m_max,temperature_2m_min,precipitation_sum,weathercode,windspeed_10m_max"
    f"&timezone=America/Sao_Paulo&forecast_days=4"
)

ICON_BASE = "https://raw.githubusercontent.com/erikflowers/weather-icons/master/svg/wi-{}.svg"

# Mapa reestruturado: cada condição tem variante "day" e "night" explícita,
# assim a escolha de dia/noite não depende do condition_slug (que pode vir em cache).
HG_ICON_MAP = {
    "clear":   {"day": ("day-sunny",     (245,158,11)), "night": ("night-clear",   (165,180,252))},
    "cloud":   {"day": ("cloudy",        (203,213,225)), "night": ("cloudy",        (203,213,225))},
    "cloudly": {"day": ("day-cloudy",    (226,232,240)), "night": ("night-cloudy",  (203,213,225))},
    "fog":     {"day": ("fog",           (226,232,240)), "night": ("fog",           (226,232,240))},
    "hail":    {"day": ("hail",          (147,197,253)), "night": ("hail",          (147,197,253))},
    "rain":    {"day": ("rain",          (96,165,250)),  "night": ("night-rain",    (96,165,250))},
    "sleet":   {"day": ("sleet",         (147,197,253)), "night": ("sleet",         (147,197,253))},
    "snow":    {"day": ("snow",          (147,197,253)), "night": ("snow",          (147,197,253))},
    "storm":   {"day": ("storm-showers", (165,180,252)),  "night": ("storm-showers", (165,180,252))},
    "none":    {"day": ("day-cloudy",    (226,232,240)), "night": ("night-cloudy",  (203,213,225))},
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
    0:  ("day-sunny",      (245,158,11)),
    1:  ("day-cloudy",     (226,232,240)),
    2:  ("day-cloudy",     (226,232,240)),
    3:  ("cloudy",         (203,213,225)),
    45: ("fog",            (226,232,240)),
    48: ("fog",            (226,232,240)),
    51: ("sprinkle",       (96,165,250)),
    53: ("sprinkle",       (96,165,250)),
    55: ("sprinkle",       (96,165,250)),
    61: ("rain",           (96,165,250)),
    63: ("rain",           (96,165,250)),
    65: ("rain",           (96,165,250)),
    71: ("snow",           (147,197,253)),
    73: ("snow",           (147,197,253)),
    75: ("snow",           (147,197,253)),
    80: ("showers",        (96,165,250)),
    81: ("showers",        (96,165,250)),
    82: ("showers",        (96,165,250)),
    95: ("storm-showers",  (165,180,252)),
    96: ("storm-showers",  (165,180,252)),
    99: ("thunderstorm",   (165,180,252)),
}

OM_DESC_MAP = {
    0:  "Céu Limpo",
    1:  "Parc. Nublado",
    2:  "Parc. Nublado",
    3:  "Nublado",
    45: "Névoa",
    48: "Névoa",
    51: "Garoa",
    53: "Garoa",
    55: "Garoa",
    61: "Chuva",
    63: "Chuva",
    65: "Chuva Forte",
    71: "Neve",
    73: "Neve",
    75: "Neve Forte",
    80: "Pancadas",
    81: "Pancadas",
    82: "Pancadas",
    95: "Tempestade",
    96: "Tempestade",
    99: "Tempestade",
}

def hg_icone(condition, is_dia=True):
    # Remove sufixo _day/_night do condition_slug e escolhe a variante
    # pelo horário real (is_dia), não pelo que a API HG Brasil diz que é "agora".
    base = (condition or "none").replace("_day", "").replace("_night", "")
    entry = HG_ICON_MAP.get(base, HG_ICON_MAP["none"])
    return entry["day"] if is_dia else entry["night"]

def hg_desc(descricao):
    return HG_DESC_MAP.get(descricao, descricao)

def om_icone(wmo):
    return OM_ICON_MAP.get(wmo, ("day-cloudy", (226,232,240)))

def om_desc(wmo):
    return OM_DESC_MAP.get(wmo, "Variável")

def esta_de_dia(sunrise_str, sunset_str):
    """Compara o horário real (America/Sao_Paulo) com sunrise/sunset já em HH:MM.
    sunrise/sunset não mudam minuto a minuto, então continuam válidos mesmo
    se a resposta da HG Brasil vier de cache; só o 'agora' precisa ser real."""
    tz = ZoneInfo("America/Sao_Paulo")
    agora = datetime.now(tz).time()
    try:
        sr_t = datetime.strptime(sunrise_str, "%H:%M").time()
        ss_t = datetime.strptime(sunset_str, "%H:%M").time()
    except Exception:
        return True
    return sr_t <= agora <= ss_t

def cache_icone(nome, cor, tamanho=52):
    cor_str = f"{cor[0]}-{cor[1]}-{cor[2]}"
    path = f"/tmp/wef_{nome}_{cor_str}_{tamanho}.png"
    if os.path.exists(path):
        return Image.open(path).convert("RGBA")
    try:
        url = ICON_BASE.format(nome)
        with urllib.request.urlopen(url) as r:
            svg = r.read()
        png = cairosvg.svg2png(bytestring=svg, output_width=tamanho, output_height=tamanho)
        img = Image.open(io.BytesIO(png)).convert("RGBA")
        _, _, _, a = img.split()
        tinted = Image.merge("RGBA", [
            Image.new("L", img.size, cor[0]),
            Image.new("L", img.size, cor[1]),
            Image.new("L", img.size, cor[2]),
            a
        ])
        tinted.save(path)
        return tinted
    except Exception as e:
        print(f"Erro icone {nome}: {e}")
        return None

def colar_icone(img, ic, cx, cy):
    if ic is None: return
    iw, ih = ic.size
    img.paste(ic, (cx - iw//2, cy - ih//2), ic)

def converter_hora(hora_str):
    try:
        t = datetime.strptime(hora_str.strip(), "%I:%M %p")
        return t.strftime("%H:%M")
    except:
        try:
            t = datetime.strptime(hora_str.strip(), "%I:%M%p")
            return t.strftime("%H:%M")
        except:
            return hora_str

def buscar_hg():
    r = requests.get(HG_URL, timeout=15)
    r.raise_for_status()
    return r.json()["results"]

def buscar_om():
    r = requests.get(OM_URL, timeout=15)
    r.raise_for_status()
    return r.json()

def fonte(tam, bold=False):
    paths = [
        f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if bold else ''}.ttf",
        f"/usr/share/fonts/truetype/liberation/LiberationSans-{'Bold' if bold else 'Regular'}.ttf",
    ]
    for p in paths:
        if os.path.exists(p):
            try: return ImageFont.truetype(p, tam)
            except: pass
    return ImageFont.load_default()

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

def gerar_imagem(hg, om):
    img  = Image.new("RGB", (LARGURA, ALTURA), (255,255,255))
    draw = ImageDraw.Draw(img)

    for y in range(ALTURA):
        t = y / ALTURA
        draw.line([(0,y),(LARGURA,y)], fill=(
            int(18 - t*8), int(40 - t*14), int(84 - t*24)
        ))

    fb28 = fonte(28, bold=True)
    fb13 = fonte(13, bold=True)
    fb11 = fonte(11, bold=True)
    fb10 = fonte(10, bold=True)
    f9   = fonte(9)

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

    # Vento de hoje: usa o máximo do dia do Open-Meteo em vez do vento
    # instantâneo da HG Brasil (que reflete só o momento da consulta/cache).
    om_d = om["daily"]
    if "windspeed_10m_max" in om_d and len(om_d["windspeed_10m_max"]) > 0:
        vento0 = f"{round(om_d['windspeed_10m_max'][0])} km/h"
    else:
        vento0 = hg.get("wind_speedy", "0 km/h")

    draw.text((14, 10), "Santa Rosa - RS", font=fb13, fill=(255,255,255))

    nome_ic, cor_ic = hg_icone(condition, is_dia)
    ic_hoje = cache_icone(nome_ic, cor_ic, tamanho=54)
    colar_icone(img, ic_hoje, 42, 65)

    # Mínima em azul, barra em branco, máxima em laranja (mesmas cores dos próximos dias)
    x_t = 78
    for txt, cor in [(f"{tmin0}°", (125,190,255)), ("/", (255,255,255)), (f"{tmax0}°", (255,138,92))]:
        draw.text((x_t, 40), txt, font=fb28, fill=cor)
        x_t += int(draw.textlength(txt, font=fb28))
    draw.text((90, 78), desc0[:18],            font=fb11, fill=(191,219,254))

    cy_info = 106
    nome_ic2, cor_ic2 = hg_icone("rain", is_dia)
    ic_chuva = cache_icone(nome_ic2, cor_ic2, tamanho=18)
    colar_icone(img, ic_chuva, 20, cy_info+6)
    draw.text((32, cy_info),    f"{chuva0:.0f} mm", font=fb10, fill=(147,197,253))
    draw.text((32, cy_info+13), "Chuva",             font=f9,   fill=(156,172,200))

    draw.text((105, cy_info),    f"{umid}%", font=fb10, fill=(147,197,253))
    draw.text((105, cy_info+13), "Umidade",  font=f9,   fill=(156,172,200))

    draw.text((32,  cy_info+30), str(vento0),   font=fb10, fill=(147,197,253))
    draw.text((32,  cy_info+43), "Vento máx.",  font=f9,   fill=(156,172,200))

    draw.text((105, cy_info+30), f"{sr}  {ss}", font=fb10, fill=(147,197,253))
    draw.text((105, cy_info+43), "Nasc / Pôr",  font=f9,   fill=(156,172,200))

    draw.line([(193,8),(193,ALTURA-8)], fill=(51,75,120), width=1)

    row_h = (ALTURA - 16) // 3
    dias = []

    if len(forecast) > 1:
        d = forecast[1]
        dias.append({
            "nome":   nome_dia_hg(d.get("weekday",""), 1),
            "desc":   hg_desc(d.get("description", "")),
            "tx":     d["max"],
            "tn":     d["min"],
            "chuva":  d.get("rain", 0) or 0,
            "icone":  hg_icone(d.get("condition", "none_day"), True),
        })

    for idx in [2, 3]:
        if idx < len(om_d["time"]):
            wmo = om_d["weathercode"][idx]
            dias.append({
                "nome":  nome_dia_om(om_d["time"][idx], idx),
                "desc":  om_desc(wmo),
                "tx":    round(om_d["temperature_2m_max"][idx]),
                "tn":    round(om_d["temperature_2m_min"][idx]),
                "chuva": om_d.get("precipitation_sum", [0]*4)[idx] or 0,
                "icone": om_icone(wmo),
            })

    for ri, dia in enumerate(dias[:3]):
        ry = 8 + ri * row_h
        if ri > 0:
            draw.line([(197, ry),(LARGURA-6, ry)], fill=(51,75,120), width=1)

        cy_row = ry + row_h//2 - 12

        draw.text((200, cy_row),    dia["nome"],      font=fb10, fill=(255,255,255))
        draw.text((200, cy_row+14), dia["desc"][:14], font=f9,   fill=(156,172,200))

        nome_ic3, cor_ic3 = dia["icone"]
        ic = cache_icone(nome_ic3, cor_ic3, tamanho=30)
        colar_icone(img, ic, 282, cy_row+10)

        if dia["chuva"] > 0:
            txt_mm = f"{dia['chuva']:.0f}mm"
            tw_mm  = draw.textlength(txt_mm, font=f9)
            draw.text((282 - int(tw_mm)//2, cy_row+26), txt_mm, font=f9, fill=(125,180,255))

        n_txt = f"{dia['tn']}°"
        t_txt = f"{dia['tx']}°"
        tw    = draw.textlength(n_txt, font=fb11)
        draw.text((LARGURA-58,           cy_row), n_txt, font=fb11, fill=(125,190,255))
        draw.text((LARGURA-58+int(tw)+3, cy_row), t_txt, font=fb11, fill=(255,138,92))

    try:
        logo_url = "https://raw.githubusercontent.com/gitprocessoscoopermil/previsao-tempo/main/logotipo-coopermil-jpg.jpg"
        with urllib.request.urlopen(logo_url) as r:
            logo_data = r.read()
        logo = Image.open(io.BytesIO(logo_data)).convert("RGBA")
        data = np.array(logo)
        r2, g2, b2 = data[:,:,0], data[:,:,1], data[:,:,2]
        mask = (r2 > 220) & (g2 > 220) & (b2 > 220)
        data[:,:,3] = np.where(mask, 0, 255)
        data[:,:,0] = 255; data[:,:,1] = 255; data[:,:,2] = 255  # logo branco
        logo = Image.fromarray(data)
        ratio = 22 / logo.height
        logo  = logo.resize((int(logo.width * ratio), 22), Image.LANCZOS)
        img.paste(logo, (6, ALTURA - 28), logo)
    except Exception as e:
        print(f"Logo erro: {e}")

    return img

def main():
    agora_br = datetime.now(ZoneInfo("America/Sao_Paulo"))
    print(f"[DEBUG] Horário local (São Paulo): {agora_br.strftime('%Y-%m-%d %H:%M:%S')}")

    print("Buscando dados HG Brasil...")
    hg = buscar_hg()
    print(f"[DEBUG] HG condition_slug: {hg.get('condition_slug')} | from_cache no JSON raiz")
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
