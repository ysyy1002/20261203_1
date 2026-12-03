-- psql -U postgres -c "CREATE DATABASE crawling ENCODING 'UTF8'"
-- psql -U postgres -d crawling -f schema.sql

CREATE TABLE IF NOT EXISTS quotes (
    id      SERIAL PRIMARY KEY,
    text    TEXT         NOT NULL,
    author  VARCHAR(100) NOT NULL,
    tags    TEXT[]       NOT NULL DEFAULT '{}',
    CONSTRAINT uq_quotes_text_author UNIQUE (text, author)
);

CREATE INDEX IF NOT EXISTS idx_quotes_author ON quotes (author);
CREATE INDEX IF NOT EXISTS idx_quotes_tags   ON quotes USING GIN (tags);
