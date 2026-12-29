-- That a text has no mistakes is shown by the page. This removes the sentence at the start of the stored summaries
-- 16: the first character after the sentence
UPDATE corrections SET result = json_set(result, '$.summary', substr(json_extract(result, '$.summary'), 16))
WHERE json_extract(result, '$.summary') LIKE '間違いは見つかりませんでした。%';
UPDATE conversation_summaries
SET result = json_set(
    result, '$.overview', substr(json_extract(result, '$.overview'), 16), '$.is_flawless', json('true')
)
WHERE json_extract(result, '$.overview') LIKE '間違いは見つかりませんでした。%';
