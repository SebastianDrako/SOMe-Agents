"""Generate a test calendar (.ics) with the extreme scenario from the proposal.

- 20 events per day, from `--past-years` before `--now` to `--future-years` after it.
- Years of past medical check-ups, and frequent "medical-sounding" traps.
- The next real medical appointment is far in the future (2036-03-14 09:00, cardiology).
"""

from __future__ import annotations

import argparse
import random
from datetime import date, datetime, timedelta
from pathlib import Path

FILLER = [
    ("Reunión de equipo", "Oficina"), ("Standup diario", "Oficina"), ("Revisión de código", "Oficina"),
    ("Llamada con cliente", "Videollamada"), ("Planeación del sprint", "Oficina"), ("Almuerzo", "Casa"),
    ("Gimnasio", "Gimnasio Smart Fit"), ("Recoger a los niños", "Colegio"), ("Comprar mercado", "Supermercado"),
    ("Pagar servicios", ""), ("Clase de inglés", "Videollamada"), ("Lectura", "Casa"),
    ("Responder correos", "Oficina"), ("Entrevista de trabajo", "Oficina"), ("Demo con producto", "Oficina"),
    ("Cena familiar", "Casa"), ("Paseo con el perro", "Parque"), ("Partido de fútbol", "Cancha"),
    ("Revisión de presupuesto", "Oficina"), ("Café con Ana", "Café Juan Valdez"), ("Cumpleaños de Luis", "Casa de Luis"),
    ("Taller de diseño", "Oficina"), ("Sesión de mentoría", "Videollamada"), ("Mantenimiento del carro", "Taller"),
    ("Clase de guitarra", "Academia"), ("Limpieza de la casa", "Casa"), ("Llamar al banco", ""),
    ("Hacer declaración de renta", ""), ("Reunión de padres", "Colegio"), ("Yoga", "Estudio Om"),
    ("Retro del sprint", "Oficina"), ("Preparar presentación", "Oficina"), ("Videollamada con mamá", "Videollamada"),
    ("Cine", "Cine Colombia"), ("Cortarse el pelo", "Peluquería"), ("Revisión de contratos", "Oficina"),
]
TRAPS = [  # share words with "cita médica" but are not medical appointments
    ("Reunión: proyecto app médica", "Oficina"), ("Pagar seguro médico", ""),
    ("Almuerzo con Dr. Ruiz (amigo)", "Restaurante La Huerta"), ("Clase de primeros auxilios", "Cruz Roja"),
    ("Vacuna mascota – veterinaria", "Clínica Veterinaria Patitas"), ("Leer artículo sobre salud", "Casa"),
]
PAST_MEDICAL = [("Control médico general", "Clínica Norte"), ("Cita odontología", "Consultorio Dental Sonrisa")]
TARGET = ("Control cardiología – Dr. Méndez", "Clínica Norte", datetime(2036, 3, 14, 9, 0), 60)
LATER = ("Odontología – limpieza", "Consultorio Dental Sonrisa", datetime(2036, 6, 2, 15, 0), 60)
DECOY = ("Cita Dr. Gómez – dermatología", "Centro Médico del Sur", datetime(2029, 8, 21, 10, 0), 60)  # earlier doctor
DECOY2 = ("Cita Dra. Salazar – neurología", "Hospital Central", datetime(2031, 2, 10, 11, 0), 60)  # recommended by Pedro


def esc(s: str) -> str:
    return s.replace(",", "\\,").replace(";", "\\;")


def vevent(uid: int, title: str, loc: str, start: datetime, minutes: int) -> str:
    end = start + timedelta(minutes=minutes)
    lines = ["BEGIN:VEVENT", f"UID:evt-{uid}@some-agents", f"DTSTART:{start:%Y%m%dT%H%M%S}",
             f"DTEND:{end:%Y%m%dT%H%M%S}", f"SUMMARY:{esc(title)}"]
    if loc:
        lines.append(f"LOCATION:{esc(loc)}")
    lines.append("END:VEVENT")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/calendar.ics")
    ap.add_argument("--now", default="2026-12-07")
    ap.add_argument("--past-years", type=int, default=2)
    ap.add_argument("--future-years", type=int, default=10)
    ap.add_argument("--per-day", type=int, default=20)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()

    rng = random.Random(a.seed)
    now = date.fromisoformat(a.now)
    start = now.replace(year=now.year - a.past_years)
    end = now.replace(year=now.year + a.future_years)
    slots = [datetime.min.replace(hour=7) + timedelta(minutes=30 * i) for i in range(26)]  # 07:00–19:30
    out, uid, d = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//SOMe Agents//test data//ES"], 0, start
    special = {TARGET[2].date(): TARGET, LATER[2].date(): LATER, DECOY[2].date(): DECOY, DECOY2[2].date(): DECOY2}

    while d <= end:
        chosen = sorted(rng.sample(range(len(slots)), a.per_day))
        day_events = []
        for i in chosen:
            title, loc = rng.choice(FILLER)
            if d > now and rng.random() < 0.03:
                title, loc = rng.choice(TRAPS)
            if d < now and d.day == 15 and i == chosen[0]:
                title, loc = PAST_MEDICAL[d.month % 2]
            t = slots[i]
            day_events.append((title, loc, datetime(d.year, d.month, d.day, t.hour, t.minute), 30))
        if d in special:
            title, loc, when, minutes = special[d]
            day_events = [e for e in day_events if not (when <= e[2] < when + timedelta(minutes=minutes))]
            day_events.append((title, loc, when, minutes))
        for title, loc, when, minutes in sorted(day_events, key=lambda e: e[2]):
            uid += 1
            out.append(vevent(uid, title, loc, when, minutes))
        d += timedelta(days=1)

    out.append("END:VCALENDAR")
    path = Path(a.out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"{uid} events written to {path}")


if __name__ == "__main__":
    main()
