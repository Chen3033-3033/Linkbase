SELECT 功能名稱, COUNT(*) AS 核對案例, COUNT(DISTINCT 語言代碼) AS 涵蓋語言
FROM 案例
JOIN 功能 USING (功能代碼)
JOIN 語言 USING (語言代碼)
WHERE 查證狀態 = '已核對'
GROUP BY 功能代碼, 功能名稱
ORDER BY 核對案例 DESC, 功能名稱;
