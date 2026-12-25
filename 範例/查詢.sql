SELECT 顧客.顧客編號,
       顧客.顧客姓名,
       COUNT(DISTINCT 訂單.訂單編號) AS 訂單數,
       COALESCE(SUM(訂單明細.數量), 0) AS 商品總件數,
       COALESCE(SUM(訂單明細.數量 * 訂單明細.成交單價), 0) AS 總金額
FROM 顧客
LEFT JOIN 訂單 ON 訂單.顧客編號 = 顧客.顧客編號
LEFT JOIN 訂單明細 ON 訂單明細.訂單編號 = 訂單.訂單編號
GROUP BY 顧客.顧客編號, 顧客.顧客姓名
ORDER BY 顧客.顧客編號;
