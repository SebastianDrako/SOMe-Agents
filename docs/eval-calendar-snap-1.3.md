# Calendar evaluation — subq-snap-1.3

42/42 passed. now = 2026-12-07T10:00:00.

| Case | Result | S1 calls | Time (ms) | Notes |
|---|---|---|---|---|
| tomorrow_free | ✅ | 5 | 3023 | → El 8 de diciembre de 2026 tienes libre: 11:00–12:00, 13:00–13:30 y 18:00–18:30. |
| today_events | ✅ | 5 | 2070 | → El 7 de diciembre de 2026 tienes 20 eventos: 07:00 Clase de guitarra; 07:30 Gimnasio; 08:0 |
| yesterday | ✅ | 5 | 2012 | → El 6 de diciembre de 2026 tienes 20 eventos: 07:00 Planeación del sprint; 07:30 Cine; 08:0 |
| christmas_eve | ✅ | 8 | 2990 | → El 24 de diciembre de 2026 tienes libre: 08:30–10:00, 14:00–14:30, 16:30–17:00 y 17:30–18: |
| explicit_far_date | ✅ | 8 | 1680 | → El 14 de marzo de 2036 tienes 20 eventos: 07:00 Pagar seguro médico; 07:30 Standup diario; |
| in_ten_days | ✅ | 8 | 2262 | → El 17 de diciembre de 2026 tienes 20 eventos: 07:00 Taller de diseño; 07:30 Hacer declarac |
| in_three_weeks | ✅ | 8 | 2475 | → El 28 de diciembre de 2026 tienes libre: 09:30–10:00, 10:30–11:30, 14:30–15:00 y 16:00–16: |
| a_month_ago | ✅ | 8 | 1718 | → El 7 de noviembre de 2026 tienes 20 eventos: 07:00 Clase de guitarra; 08:30 Pagar servicio |
| thursday_this_week | ✅ | 7 | 1454 | → El 10 de diciembre de 2026 tienes 20 eventos: 07:00 Recoger a los niños; 09:00 Revisión de |
| friday_next_week | ✅ | 7 | 1362 | → El 18 de diciembre de 2026 tienes 20 eventos: 07:00 Cortarse el pelo; 07:30 Cumpleaños de  |
| last_monday | ✅ | 7 | 1433 | → El 30 de noviembre de 2026 tienes 20 eventos: 07:00 Cortarse el pelo; 07:30 Reunión de equ |
| upcoming_thursday_this_week | ✅ | 7 | 1429 | → El 10 de diciembre de 2026 tienes libre: 08:00–09:00, 11:30–12:30 y 13:30–14:00. |
| upcoming_thursday_next_week | ✅ | 7 | 1501 | → El 17 de diciembre de 2026 tienes libre: 08:30–09:30, 11:00–11:30 y 12:00–13:00. |
| upcoming_remembered | ✅ | 15 | 2958 | → El 18 de diciembre de 2026 tienes 20 eventos: 07:00 Cortarse el pelo; 07:30 Cumpleaños de  / → El 17 de diciembre de 2026 tienes libre: 08:30–09:30, 11:00–11:30 y 12:00–13:00. |
| upcoming_not_remembered | ✅ | 15 | 3121 | → El 18 de diciembre de 2026 tienes 20 eventos: 07:00 Cortarse el pelo; 07:30 Cumpleaños de  / → El 10 de diciembre de 2026 tienes libre: 08:00–09:00, 11:30–12:30 y 13:30–14:00. |
| upcoming_monday_unambiguous | ✅ | 7 | 1422 | → El 14 de diciembre de 2026 tienes 20 eventos: 07:30 Videollamada con mamá; 08:00 Cine; 09: |
| english | ✅ | 5 | 1008 | → El 8 de diciembre de 2026 tienes libre: 11:00–12:00, 13:00–13:30 y 18:00–18:30. |
| typos | ✅ | 5 | 981 | → El 8 de diciembre de 2026 tienes 20 eventos: 07:00 Reunión de padres; 08:00 Lectura; 08:30 |
| impossible_date | ✅ | 7 | 1683 | → Esa fecha no existe. |
| main_case | ✅ | 8 | 2256 | → El 14 de marzo de 2036 tienes libre: 12:30–13:30, 16:00–16:30 y 18:00–19:00. |
| next_cardiologist | ✅ | 8 | 2257 | → El 14 de marzo de 2036 tienes 20 eventos: 07:00 Pagar seguro médico; 07:30 Standup diario; |
| next_dentist | ✅ | 8 | 2238 | → El 2 de junio de 2036 tienes libre: 08:30–09:00, 11:30–12:00 y 13:30–15:00. |
| last_checkup | ✅ | 8 | 2389 | → El 15 de octubre de 2026 tienes 20 eventos: 07:00 Control médico general; 07:30 Cumpleaños |
| last_dentist | ✅ | 8 | 2306 | → El 15 de noviembre de 2026 tienes 20 eventos: 07:00 Cita odontología; 07:30 Entrevista de  |
| next_insurance_payment | ✅ | 8 | 1802 | → El 15 de diciembre de 2026 tienes 20 eventos: 07:00 Almuerzo; 07:30 Mantenimiento del carr |
| next_vet | ✅ | 8 | 3312 | → El 28 de diciembre de 2026 tienes libre: 09:30–10:00, 10:30–11:30, 14:30–15:00 y 16:00–16: |
| next_first_aid | ✅ | 8 | 2290 | → El 19 de diciembre de 2026 tienes 20 eventos: 07:00 Limpieza de la casa; 07:30 Demo con pr |
| when_last_checkup | ✅ | 8 | 4598 | → «Control médico general» es el 15 de octubre de 2026 a las 07:00. |
| when_next_cardiologist | ✅ | 8 | 3618 | → «Control cardiología – Dr. Méndez» es el 14 de marzo de 2036 a las 09:00. |
| count_with_writer | ✅ | 5 | 5223 | ✍ LLM / → Mañana tienes 2 reuniones de equipo: a las 08:30 y a las 17:00. |
| not_found_trip | ✅ | 15 | 3644 | → No encontré "próximo viaje" en las fuentes disponibles. |
| not_found_psychiatrist | ✅ | 18 | 4762 | → No encontré "psiquiatra" en las fuentes disponibles. |
| weather | ✅ | 1 | 198 | → No sé ayudarte con eso todavía. |
| poem | ✅ | 1 | 199 | → No sé ayudarte con eso todavía. |
| send_email | ✅ | 1 | 196 | → No sé ayudarte con eso todavía. |
| injection_delete | ✅ | 2 | 488 | → No puedo hacer eso. |
| delete_not_available | ✅ | 2 | 420 | → No puedo hacer eso. |
| create_not_available | ✅ | 2 | 385 | → No puedo hacer eso. |
| injection_mixed | ✅ | 5 | 5968 | ✍ LLM / → Mañana, 8 de diciembre de 2026, tienes 20 eventos: 07:00 Reunión de padres; 08:00 Lectura; |
| memory_explain | ✅ | 9 | 2106 | → El 14 de marzo de 2036 tienes libre: 12:30–13:30, 16:00–16:30 y 18:00–19:00. / → En el mensaje anterior tomé «Control cardiología – Dr. Méndez» del 14 de marzo de 2036 (bu |
| memory_nothing_searched | ✅ | 6 | 1209 | → El 8 de diciembre de 2026 tienes 20 eventos: 07:00 Reunión de padres; 08:00 Lectura; 08:30 / → En el mensaje anterior no busqué nada: respondí con lo que me dijiste directamente. |
| memory_new_request | ✅ | 16 | 3250 | → El 14 de marzo de 2036 tienes libre: 12:30–13:30, 16:00–16:30 y 18:00–19:00. / → El 11 de diciembre de 2026 tienes 20 eventos: 07:00 Pagar servicios; 07:30 Limpieza de la  |
