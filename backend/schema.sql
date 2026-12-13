-- Re-runnable: drops and recreates both tables.
DROP TABLE IF EXISTS leave_requests, employees;

CREATE TABLE employees (
    id          integer PRIMARY KEY,
    name        text NOT NULL,
    department  text NOT NULL,
    hire_date   date NOT NULL
);

CREATE TABLE leave_requests (
    id           integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    employee_id  integer NOT NULL REFERENCES employees (id),
    leave_type   text NOT NULL CHECK (leave_type IN ('vacation', 'sick', 'personal')),
    start_date   date NOT NULL,
    end_date     date NOT NULL,
    -- Working days only. Saved at creation so the balance is a simple SUM.
    days         integer NOT NULL CHECK (days > 0),
    status       text NOT NULL DEFAULT 'pending'
                 CHECK (status IN ('pending', 'approved', 'declined', 'cancelled')),
    created_at   timestamptz NOT NULL DEFAULT now(),
    CHECK (end_date >= start_date)
);

CREATE INDEX leave_requests_employee_idx ON leave_requests (employee_id, start_date);
