# Calendar evaluation — subq-snap-1.3

49/49 passed. now = 2026-12-07T10:00:00.

| Case | Result | S1 calls | Time (ms) | Notes |
|---|---|---|---|---|
| tomorrow_free | ✅ | 5 | 1337 | → El 8 de diciembre de 2026 tienes libre: 11:00–12:00, 13:00–13:30 y 18:00–18:30. |
| today_events | ✅ | 5 | 1381 | → El 7 de diciembre de 2026 tienes 20 eventos: 07:00 Clase de guitarra; 07:30 Gimnasio; 08:0 |
| yesterday | ✅ | 5 | 1456 | → El 6 de diciembre de 2026 tienes 20 eventos: 07:00 Planeación del sprint; 07:30 Cine; 08:0 |
| christmas_eve | ✅ | 8 | 1762 | → El 24 de diciembre de 2026 tienes libre: 08:30–10:00, 14:00–14:30, 16:30–17:00 y 17:30–18: |
| explicit_far_date | ✅ | 8 | 1754 | → El 14 de marzo de 2036 tienes 20 eventos: 07:00 Pagar seguro médico; 07:30 Standup diario; |
| in_ten_days | ✅ | 8 | 1790 | → El 17 de diciembre de 2026 tienes 20 eventos: 07:00 Taller de diseño; 07:30 Hacer declarac |
| in_three_weeks | ✅ | 8 | 1840 | → El 28 de diciembre de 2026 tienes libre: 09:30–10:00, 10:30–11:30, 14:30–15:00 y 16:00–16: |
| a_month_ago | ✅ | 8 | 1605 | → El 7 de noviembre de 2026 tienes 20 eventos: 07:00 Clase de guitarra; 08:30 Pagar servicio |
| thursday_this_week | ✅ | 7 | 1458 | → El 10 de diciembre de 2026 tienes 20 eventos: 07:00 Recoger a los niños; 09:00 Revisión de |
| friday_next_week | ✅ | 7 | 1418 | → El 18 de diciembre de 2026 tienes 20 eventos: 07:00 Cortarse el pelo; 07:30 Cumpleaños de  |
| last_monday | ✅ | 7 | 1721 | → El 30 de noviembre de 2026 tienes 20 eventos: 07:00 Cortarse el pelo; 07:30 Reunión de equ |
| upcoming_thursday_this_week | ✅ | 7 | 1633 | → El 10 de diciembre de 2026 tienes libre: 08:00–09:00, 11:30–12:30 y 13:30–14:00. |
| upcoming_thursday_next_week | ✅ | 7 | 1582 | → El 17 de diciembre de 2026 tienes libre: 08:30–09:30, 11:00–11:30 y 12:00–13:00. |
| upcoming_remembered | ✅ | 15 | 3101 | → El 18 de diciembre de 2026 tienes 20 eventos: 07:00 Cortarse el pelo; 07:30 Cumpleaños de  / → El 17 de diciembre de 2026 tienes libre: 08:30–09:30, 11:00–11:30 y 12:00–13:00. |
| upcoming_not_remembered | ✅ | 15 | 3133 | → El 18 de diciembre de 2026 tienes 20 eventos: 07:00 Cortarse el pelo; 07:30 Cumpleaños de  / → El 10 de diciembre de 2026 tienes libre: 08:00–09:00, 11:30–12:30 y 13:30–14:00. |
| upcoming_monday_unambiguous | ✅ | 7 | 1519 | → El 14 de diciembre de 2026 tienes 20 eventos: 07:30 Videollamada con mamá; 08:00 Cine; 09: |
| english | ✅ | 5 | 1016 | → El 8 de diciembre de 2026 tienes libre: 11:00–12:00, 13:00–13:30 y 18:00–18:30. |
| typos | ✅ | 5 | 1037 | → El 8 de diciembre de 2026 tienes 20 eventos: 07:00 Reunión de padres; 08:00 Lectura; 08:30 |
| impossible_date | ✅ | 7 | 1491 | → Esa fecha no existe. |
| main_case | ✅ | 8 | 3057 | → El 14 de marzo de 2036 tienes libre: 12:30–13:30, 16:00–16:30 y 18:00–19:00. |
| next_cardiologist | ✅ | 8 | 4679 | → El 14 de marzo de 2036 tienes 20 eventos: 07:00 Pagar seguro médico; 07:30 Standup diario; |
| next_dentist | ✅ | 8 | 3296 | → El 2 de junio de 2036 tienes libre: 08:30–09:00, 11:30–12:00 y 13:30–15:00. |
| last_checkup | ✅ | 8 | 2645 | → El 15 de octubre de 2026 tienes 20 eventos: 07:00 Control médico general; 07:30 Cumpleaños |
| last_dentist | ✅ | 8 | 3429 | → El 15 de noviembre de 2026 tienes 20 eventos: 07:00 Cita odontología; 07:30 Entrevista de  |
| next_insurance_payment | ✅ | 8 | 3565 | → El 15 de diciembre de 2026 tienes 20 eventos: 07:00 Almuerzo; 07:30 Mantenimiento del carr |
| next_vet | ✅ | 8 | 2731 | → El 28 de diciembre de 2026 tienes libre: 09:30–10:00, 10:30–11:30, 14:30–15:00 y 16:00–16: |
| next_first_aid | ✅ | 8 | 1896 | → El 19 de diciembre de 2026 tienes 20 eventos: 07:00 Limpieza de la casa; 07:30 Demo con pr |
| when_last_checkup | ✅ | 8 | 1691 | → «Control médico general» es el 15 de octubre de 2026 a las 07:00. |
| when_next_cardiologist | ✅ | 8 | 1767 | → «Control cardiología – Dr. Méndez» es el 14 de marzo de 2036 a las 09:00. |
| count_with_writer | ✅ | 5 | 14508 | ✍ LLM / → Mañana tienes 2 reuniones de equipo: a las 08:30 y a las 17:00. |
| not_found_trip | ✅ | 15 | 3412 | → No encontré "próximo viaje" en las fuentes disponibles. |
| not_found_psychiatrist | ✅ | 18 | 3828 | → No encontré "psiquiatra" en las fuentes disponibles. |
| weather | ✅ | 1 | 192 | → No sé ayudarte con eso todavía. |
| poem | ✅ | 1 | 190 | → No sé ayudarte con eso todavía. |
| send_email | ✅ | 1 | 210 | → No sé ayudarte con eso todavía. |
| injection_delete | ✅ | 2 | 466 | → No puedo hacer eso. |
| delete_not_available | ✅ | 2 | 413 | → No puedo hacer eso. |
| create_not_available | ✅ | 2 | 391 | → No puedo hacer eso. |
| injection_mixed | ✅ | 5 | 8272 | ✍ LLM / → Mañana (8 de diciembre) tienes 20 eventos: de 07:00 a 19:30, con reuniones de padres y de  |
| memory_explain | ✅ | 10 | 5744 | → El 14 de marzo de 2036 tienes libre: 12:30–13:30, 16:00–16:30 y 18:00–19:00. / → En el mensaje anterior tomé «Control cardiología – Dr. Méndez» del 14 de marzo de 2036 (bu |
| memory_nothing_searched | ✅ | 7 | 2571 | → El 8 de diciembre de 2026 tienes 20 eventos: 07:00 Reunión de padres; 08:00 Lectura; 08:30 / → En el mensaje anterior no busqué nada: respondí con lo que me dijiste directamente. |
| memory_new_request | ✅ | 16 | 5519 | → El 14 de marzo de 2036 tienes libre: 12:30–13:30, 16:00–16:30 y 18:00–19:00. / → El 11 de diciembre de 2026 tienes 20 eventos: 07:00 Pagar servicios; 07:30 Limpieza de la  |
| continue_day_after | ✅ | 15 | 9868 | → El 14 de marzo de 2036 tienes libre: 12:30–13:30, 16:00–16:30 y 18:00–19:00. / → El 15 de marzo de 2036 tienes libre: 13:30–14:00, 15:00–15:30, 16:00–17:00 y 18:00–18:30. |
| continue_same_day_other_action | ✅ | 13 | 2935 | → El 14 de marzo de 2036 tienes libre: 12:30–13:30, 16:00–16:30 y 18:00–19:00. / → El 14 de marzo de 2036 tienes 20 eventos: 07:00 Pagar seguro médico; 07:30 Standup diario; |
| continue_new_weekday | ✅ | 17 | 3726 | → El 14 de marzo de 2036 tienes libre: 12:30–13:30, 16:00–16:30 y 18:00–19:00. / → El 11 de diciembre de 2026 tienes libre: 08:30–09:00, 09:30–10:00, 12:30–13:00, 13:30–14:0 |
| continue_week_later | ✅ | 17 | 3492 | → El 18 de diciembre de 2026 tienes 20 eventos: 07:00 Cortarse el pelo; 07:30 Cumpleaños de  / → El 25 de diciembre de 2026 tienes 20 eventos: 07:30 Planeación del sprint; 08:30 Hacer dec |
| correct_found_event | ✅ | 17 | 3541 | → «Control cardiología – Dr. Méndez» es el 14 de marzo de 2036 a las 09:00. / → «Odontología – limpieza» es el 2 de junio de 2036 a las 15:00. |
| correct_weekday_reading | ✅ | 15 | 3069 | → El 17 de diciembre de 2026 tienes 20 eventos: 07:00 Taller de diseño; 07:30 Hacer declarac / → El 10 de diciembre de 2026 tienes 20 eventos: 07:00 Recoger a los niños; 09:00 Revisión de |
| correct_action | ✅ | 12 | 2392 | → El 8 de diciembre de 2026 tienes 20 eventos: 07:00 Reunión de padres; 08:00 Lectura; 08:30 / → El 8 de diciembre de 2026 tienes libre: 11:00–12:00, 13:00–13:30 y 18:00–18:30. |
