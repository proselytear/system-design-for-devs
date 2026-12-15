CREATE EXTENSION btree_gist;

CREATE TABLE bookings (
    room integer NOT NULL,
    starts_at timestamptz NOT NULL,
    ends_at timestamptz NOT NULL,
    active boolean NOT NULL DEFAULT true,
    CHECK (starts_at < ends_at),
    EXCLUDE USING gist (
        room WITH =,
        tstzrange(starts_at, ends_at, '[)') WITH &&
    ) WHERE (active)
);
