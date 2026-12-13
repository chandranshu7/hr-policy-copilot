-- Employee 1 is the logged-in user. Employee 2 exists to prove we never show their data.
INSERT INTO employees (id, name, department, hire_date) VALUES
    (1, 'Alex Chen',    'Retail Banking', '2022-03-15'),
    (2, 'Priya Nair',   'Retail Banking', '2015-06-01');

INSERT INTO leave_requests (employee_id, leave_type, start_date, end_date, days, status) VALUES
    (1, 'vacation', '2026-03-16', '2026-03-20', 5, 'approved'),
    (1, 'vacation', '2026-08-04', '2026-08-07', 4, 'approved'),
    (1, 'sick',     '2026-10-14', '2026-10-14', 1, 'approved'),
    (1, 'vacation', '2026-11-23', '2026-11-24', 2, 'declined'),
    (2, 'vacation', '2026-07-06', '2026-07-17', 10, 'approved');
