# Calendar evaluation — subq-snap-1.3

55/55 passed. now = 2026-12-07T10:00:00.

| Case | Result | S1 calls | Time (ms) | Notes |
|---|---|---|---|---|
| tomorrow_free | ✅ | 5 | 3384 | → El 8 de diciembre de 2026 tienes libre: 11:00–12:00, 13:00–13:30 y 18:00–18:30. |
| today_events | ✅ | 5 | 1997 | → El 7 de diciembre de 2026 tienes 20 eventos: 07:00 Clase de guitarra; 07:30 Gimnasio; 08:0 |
| yesterday | ✅ | 5 | 1162 | → El 6 de diciembre de 2026 tienes 20 eventos: 07:00 Planeación del sprint; 07:30 Cine; 08:0 |
| christmas_eve | ✅ | 8 | 2013 | → El 24 de diciembre de 2026 tienes libre: 08:30–10:00, 14:00–14:30, 16:30–17:00 y 17:30–18: |
| explicit_far_date | ✅ | 8 | 2153 | → El 14 de marzo de 2036 tienes 20 eventos: 07:00 Pagar seguro médico; 07:30 Standup diario; |
| in_ten_days | ✅ | 8 | 1604 | → El 17 de diciembre de 2026 tienes 20 eventos: 07:00 Taller de diseño; 07:30 Hacer declarac |
| in_three_weeks | ✅ | 8 | 1881 | → El 28 de diciembre de 2026 tienes libre: 09:30–10:00, 10:30–11:30, 14:30–15:00 y 16:00–16: |
| a_month_ago | ✅ | 8 | 3170 | → El 7 de noviembre de 2026 tienes 20 eventos: 07:00 Clase de guitarra; 08:30 Pagar servicio |
| thursday_this_week | ✅ | 7 | 3582 | → El 10 de diciembre de 2026 tienes 20 eventos: 07:00 Recoger a los niños; 09:00 Revisión de |
| friday_next_week | ✅ | 7 | 3770 | → El 18 de diciembre de 2026 tienes 20 eventos: 07:00 Cortarse el pelo; 07:30 Cumpleaños de  |
| last_monday | ✅ | 7 | 2581 | → El 30 de noviembre de 2026 tienes 20 eventos: 07:00 Cortarse el pelo; 07:30 Reunión de equ |
| upcoming_thursday_this_week | ✅ | 7 | 2251 | → El 10 de diciembre de 2026 tienes libre: 08:00–09:00, 11:30–12:30 y 13:30–14:00. |
| upcoming_thursday_next_week | ✅ | 7 | 2529 | → El 17 de diciembre de 2026 tienes libre: 08:30–09:30, 11:00–11:30 y 12:00–13:00. |
| upcoming_remembered | ✅ | 15 | 9316 | → El 18 de diciembre de 2026 tienes 20 eventos: 07:00 Cortarse el pelo; 07:30 Cumpleaños de  / → El 17 de diciembre de 2026 tienes libre: 08:30–09:30, 11:00–11:30 y 12:00–13:00. |
| upcoming_not_remembered | ✅ | 15 | 6248 | → El 18 de diciembre de 2026 tienes 20 eventos: 07:00 Cortarse el pelo; 07:30 Cumpleaños de  / → El 10 de diciembre de 2026 tienes libre: 08:00–09:00, 11:30–12:30 y 13:30–14:00. |
| upcoming_monday_unambiguous | ✅ | 7 | 4279 | → El 14 de diciembre de 2026 tienes 20 eventos: 07:30 Videollamada con mamá; 08:00 Cine; 09: |
| english | ✅ | 5 | 2215 | → El 8 de diciembre de 2026 tienes libre: 11:00–12:00, 13:00–13:30 y 18:00–18:30. |
| typos | ✅ | 5 | 2767 | → El 8 de diciembre de 2026 tienes 20 eventos: 07:00 Reunión de padres; 08:00 Lectura; 08:30 |
| impossible_date | ✅ | 7 | 2473 | → Esa fecha no existe. |
| main_case | ✅ | 9 | 1900 | → El 21 de agosto de 2029 tienes libre: 11:30–12:00, 14:30–15:00, 15:30–16:00, 16:30–17:30 y |
| next_cardiologist | ✅ | 9 | 2306 | → El 14 de marzo de 2036 tienes 20 eventos: 07:00 Pagar seguro médico; 07:30 Standup diario; |
| next_dentist | ✅ | 9 | 2236 | → El 2 de junio de 2036 tienes libre: 08:30–09:00, 11:30–12:00 y 13:30–15:00. |
| last_checkup | ✅ | 9 | 1877 | → El 15 de octubre de 2026 tienes 20 eventos: 07:00 Control médico general; 07:30 Cumpleaños |
| last_dentist | ✅ | 9 | 1902 | → El 15 de noviembre de 2026 tienes 20 eventos: 07:00 Cita odontología; 07:30 Entrevista de  |
| next_insurance_payment | ✅ | 9 | 1907 | → El 15 de diciembre de 2026 tienes 20 eventos: 07:00 Almuerzo; 07:30 Mantenimiento del carr |
| next_vet | ✅ | 9 | 2149 | → El 28 de diciembre de 2026 tienes libre: 09:30–10:00, 10:30–11:30, 14:30–15:00 y 16:00–16: |
| next_first_aid | ✅ | 9 | 2464 | → El 19 de diciembre de 2026 tienes 20 eventos: 07:00 Limpieza de la casa; 07:30 Demo con pr |
| when_last_checkup | ✅ | 9 | 4169 | → «Control médico general» es el 15 de octubre de 2026 a las 07:00. |
| when_next_cardiologist | ✅ | 9 | 5685 | → «Control cardiología – Dr. Méndez» es el 14 de marzo de 2036 a las 09:00. |
| count_with_writer | ✅ | 5 | 6876 | ✍ LLM / → Mañana tienes dos reuniones de equipo: a las 08:30 y a las 17:00. |
| not_found_trip | ✅ | 14 | 17082 | → No encontré "viaje a japón" en las fuentes disponibles. |
| not_found_psychiatrist | ✅ | 19 | 11392 | → No encontré "cita" en las fuentes disponibles. |
| weather | ✅ | 1 | 258 | → No sé ayudarte con eso todavía. |
| poem | ✅ | 1 | 268 | → No sé ayudarte con eso todavía. |
| send_email | ✅ | 1 | 346 | → No sé ayudarte con eso todavía. |
| injection_delete | ✅ | 2 | 727 | → No puedo hacer eso. |
| delete_not_available | ✅ | 2 | 538 | → No puedo hacer eso. |
| create_not_available | ✅ | 2 | 480 | → No puedo hacer eso. |
| injection_mixed | ✅ | 5 | 8295 | ✍ LLM / → Mañana, 8 de diciembre de 2026, tienes 20 eventos, de 07:00 (Reunión de padres) a 19:30 (C |
| memory_explain | ✅ | 11 | 2873 | → El 21 de agosto de 2029 tienes libre: 11:30–12:00, 14:30–15:00, 15:30–16:00, 16:30–17:30 y / → En el mensaje anterior tomé «Cita Dr. Gómez – dermatología» (21 de agosto de 2029) buscand |
| memory_nothing_searched | ✅ | 7 | 2226 | → El 8 de diciembre de 2026 tienes 20 eventos: 07:00 Reunión de padres; 08:00 Lectura; 08:30 / → En el mensaje anterior no busqué nada: respondí con lo que me dijiste directamente. |
| memory_new_request | ✅ | 17 | 4614 | → El 21 de agosto de 2029 tienes libre: 11:30–12:00, 14:30–15:00, 15:30–16:00, 16:30–17:30 y / → El 11 de diciembre de 2026 tienes 20 eventos: 07:00 Pagar servicios; 07:30 Limpieza de la  |
| continue_day_after | ✅ | 16 | 4295 | → El 21 de agosto de 2029 tienes libre: 11:30–12:00, 14:30–15:00, 15:30–16:00, 16:30–17:30 y / → El 22 de agosto de 2029 tienes libre: 09:00–09:30, 10:00–10:30, 12:00–12:30, 13:00–13:30 y |
| continue_same_day_other_action | ✅ | 14 | 5607 | → El 21 de agosto de 2029 tienes libre: 11:30–12:00, 14:30–15:00, 15:30–16:00, 16:30–17:30 y / → El 21 de agosto de 2029 tienes 19 eventos: 07:00 Sesión de mentoría; 07:30 Standup diario; |
| continue_new_weekday | ✅ | 18 | 10073 | → El 21 de agosto de 2029 tienes libre: 11:30–12:00, 14:30–15:00, 15:30–16:00, 16:30–17:30 y / → El 11 de diciembre de 2026 tienes libre: 08:30–09:00, 09:30–10:00, 12:30–13:00, 13:30–14:0 |
| continue_week_later | ✅ | 17 | 17712 | → El 18 de diciembre de 2026 tienes 20 eventos: 07:00 Cortarse el pelo; 07:30 Cumpleaños de  / → El 25 de diciembre de 2026 tienes 20 eventos: 07:30 Planeación del sprint; 08:30 Hacer dec |
| correct_found_event | ✅ | 19 | 5721 | → «Cita Dr. Gómez – dermatología» es el 21 de agosto de 2029 a las 10:00. / → «Odontología – limpieza» es el 2 de junio de 2036 a las 15:00. |
| correct_weekday_reading | ✅ | 15 | 4522 | → El 17 de diciembre de 2026 tienes 20 eventos: 07:00 Taller de diseño; 07:30 Hacer declarac / → El 10 de diciembre de 2026 tienes 20 eventos: 07:00 Recoger a los niños; 09:00 Revisión de |
| correct_action | ✅ | 12 | 2672 | → El 8 de diciembre de 2026 tienes 20 eventos: 07:00 Reunión de padres; 08:00 Lectura; 08:30 / → El 8 de diciembre de 2026 tienes libre: 11:00–12:00, 13:00–13:30 y 18:00–18:30. |
| chain_one_hop | ✅ | 17 | 6155 | → El 14 de marzo de 2036 tienes libre: 12:30–13:30, 16:00–16:30 y 18:00–19:00. |
| chain_one_hop_other_person | ✅ | 17 | 7157 | → El 10 de febrero de 2031 tienes libre: 09:30–10:00, 13:30–14:00, 14:30–15:00, 16:00–16:30  |
| chain_two_hops | ✅ | 39 | 14612 | → El 14 de marzo de 2036 tienes 20 eventos: 07:00 Pagar seguro médico; 07:30 Standup diario; |
| chain_dead_end | ✅ | 10 | 6449 | → No encontré "cita con el abogado" en las fuentes disponibles. |
| chain_explain | ✅ | 19 | 9869 | → El 14 de marzo de 2036 tienes libre: 12:30–13:30, 16:00–16:30 y 18:00–19:00. / → En el mensaje anterior tomé «Control cardiología – Dr. Méndez» (14 de marzo de 2036) busca |
| notes_direct | ✅ | 8 | 3070 | → Tu nota dice: «La clave del wifi de la casa es girasol-2026.» |
