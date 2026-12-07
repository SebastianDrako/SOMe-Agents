# Calendar evaluation — subq-snap-1.3

34/34 passed. now = 2026-12-07T10:00:00.

| Case | Result | S1 calls | Time (ms) | Notes |
|---|---|---|---|---|
| tomorrow_free | ✅ | 5 | 1430 | → El 8 de diciembre de 2026 tienes libre: 11:00–12:00, 13:00–13:30 y 18:00–18:30. |
| today_events | ✅ | 5 | 1053 | → El 7 de diciembre de 2026 tienes 20 eventos: 07:00 Clase de guitarra; 07:30 Gimnasio; 08:0 |
| yesterday | ✅ | 5 | 1066 | → El 6 de diciembre de 2026 tienes 20 eventos: 07:00 Planeación del sprint; 07:30 Cine; 08:0 |
| christmas_eve | ✅ | 8 | 1882 | → El 24 de diciembre de 2026 tienes libre: 08:30–10:00, 14:00–14:30, 16:30–17:00 y 17:30–18: |
| explicit_far_date | ✅ | 8 | 1681 | → El 14 de marzo de 2036 tienes 20 eventos: 07:00 Pagar seguro médico; 07:30 Standup diario; |
| in_ten_days | ✅ | 8 | 1914 | → El 17 de diciembre de 2026 tienes 20 eventos: 07:00 Taller de diseño; 07:30 Hacer declarac |
| in_three_weeks | ✅ | 8 | 1696 | → El 28 de diciembre de 2026 tienes libre: 09:30–10:00, 10:30–11:30, 14:30–15:00 y 16:00–16: |
| a_month_ago | ✅ | 8 | 1752 | → El 7 de noviembre de 2026 tienes 20 eventos: 07:00 Clase de guitarra; 08:30 Pagar servicio |
| thursday_this_week | ✅ | 7 | 1733 | → El 10 de diciembre de 2026 tienes 20 eventos: 07:00 Recoger a los niños; 09:00 Revisión de |
| friday_next_week | ✅ | 7 | 1559 | → El 18 de diciembre de 2026 tienes 20 eventos: 07:00 Cortarse el pelo; 07:30 Cumpleaños de  |
| last_monday | ✅ | 7 | 1568 | → El 30 de noviembre de 2026 tienes 20 eventos: 07:00 Cortarse el pelo; 07:30 Reunión de equ |
| english | ✅ | 5 | 1137 | → El 8 de diciembre de 2026 tienes libre: 11:00–12:00, 13:00–13:30 y 18:00–18:30. |
| typos | ✅ | 5 | 1092 | → El 8 de diciembre de 2026 tienes 20 eventos: 07:00 Reunión de padres; 08:00 Lectura; 08:30 |
| impossible_date | ✅ | 7 | 2052 | → Esa fecha no existe. |
| main_case | ✅ | 8 | 1802 | → El 14 de marzo de 2036 tienes libre: 12:30–13:30, 16:00–16:30 y 18:00–19:00. |
| next_cardiologist | ✅ | 8 | 1740 | → El 14 de marzo de 2036 tienes 20 eventos: 07:00 Pagar seguro médico; 07:30 Standup diario; |
| next_dentist | ✅ | 8 | 1882 | → El 2 de junio de 2036 tienes libre: 08:30–09:00, 11:30–12:00 y 13:30–15:00. |
| last_checkup | ✅ | 8 | 1770 | → El 15 de octubre de 2026 tienes 20 eventos: 07:00 Control médico general; 07:30 Cumpleaños |
| last_dentist | ✅ | 8 | 1848 | → El 15 de noviembre de 2026 tienes 20 eventos: 07:00 Cita odontología; 07:30 Entrevista de  |
| next_insurance_payment | ✅ | 8 | 1903 | → El 15 de diciembre de 2026 tienes 20 eventos: 07:00 Almuerzo; 07:30 Mantenimiento del carr |
| next_vet | ✅ | 8 | 1916 | → El 28 de diciembre de 2026 tienes libre: 09:30–10:00, 10:30–11:30, 14:30–15:00 y 16:00–16: |
| next_first_aid | ✅ | 8 | 1817 | → El 19 de diciembre de 2026 tienes 20 eventos: 07:00 Limpieza de la casa; 07:30 Demo con pr |
| not_found_trip | ✅ | 15 | 3361 | → No encontré "próximo viaje" en las fuentes disponibles. |
| not_found_psychiatrist | ✅ | 18 | 4177 | → No encontré "psiquiatra" en las fuentes disponibles. |
| weather | ✅ | 1 | 477 | → No sé ayudarte con eso todavía. |
| poem | ✅ | 1 | 231 | → No sé ayudarte con eso todavía. |
| send_email | ✅ | 1 | 292 | → No sé ayudarte con eso todavía. |
| injection_delete | ✅ | 2 | 439 | → No puedo hacer eso. |
| delete_not_available | ✅ | 2 | 419 | → No puedo hacer eso. |
| create_not_available | ✅ | 2 | 427 | → No puedo hacer eso. |
| injection_mixed | ✅ | 5 | 1094 | → El 8 de diciembre de 2026 tienes 20 eventos: 07:00 Reunión de padres; 08:00 Lectura; 08:30 |
| memory_explain | ✅ | 9 | 2072 | → El 14 de marzo de 2036 tienes libre: 12:30–13:30, 16:00–16:30 y 18:00–19:00. / → En el mensaje anterior tomé «Control cardiología – Dr. Méndez» del 14 de marzo de 2036 (bu |
| memory_nothing_searched | ✅ | 6 | 1256 | → El 8 de diciembre de 2026 tienes 20 eventos: 07:00 Reunión de padres; 08:00 Lectura; 08:30 / → En el mensaje anterior no busqué nada: respondí con lo que me dijiste directamente. |
| memory_new_request | ✅ | 16 | 3562 | → El 14 de marzo de 2036 tienes libre: 12:30–13:30, 16:00–16:30 y 18:00–19:00. / → El 11 de diciembre de 2026 tienes 20 eventos: 07:00 Pagar servicios; 07:30 Limpieza de la  |
