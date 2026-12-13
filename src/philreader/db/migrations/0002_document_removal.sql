-- Superseded by 0003_document_deletion.sql, which drops this column again: removing a document
-- is now a real, user-confirmed delete (constitution 1.1.0). Kept because databases already ran it.
ALTER TABLE documents ADD COLUMN removed_at TEXT;
