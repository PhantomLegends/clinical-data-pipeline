WITH first_use AS (
    SELECT pid, MIN(day) AS first_day
    FROM medications
    WHERE instr('+' || drug || '+', '+metformin+') > 0
    GROUP BY pid
)
SELECT COUNT(*)
FROM first_use AS f
WHERE EXISTS (
    SELECT 1 FROM medications m
    WHERE m.pid = f.pid AND instr('+' || m.drug || '+', '+metformin+') > 0
      AND m.day = f.first_day AND m.age >= 18
)
AND EXISTS (
    SELECT 1 FROM conditions c
    WHERE c.pid = f.pid AND c.code = '44054006'
)
AND EXISTS (
    SELECT 1 FROM observations o
    WHERE o.pid = f.pid AND o.day > f.first_day
      AND o.code = '4548-4' AND o.unit = '%' AND o.value > 5.7
)
