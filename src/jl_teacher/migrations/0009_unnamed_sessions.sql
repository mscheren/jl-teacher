-- name: empty while name_source is 'default', the interface shows a placeholder
UPDATE sessions SET name = '' WHERE name_source = 'default';
