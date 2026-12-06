-- Q1: Revenue by plan
SELECT p.plan_name, SUM(r.amount_inr) AS total_revenue,
       AVG(r.amount_inr) AS average_amount,
       COUNT(DISTINCT r.subscriber_id) AS distinct_subscribers
FROM recharges AS r
INNER JOIN subscribers AS s ON r.subscriber_id = s.subscriber_id
INNER JOIN plans AS p ON s.plan_id = p.plan_id
WHERE r.status = 'success'
GROUP BY p.plan_name
ORDER BY total_revenue DESC, p.plan_name;

-- Q2: Subscribers without a successful recharge
SELECT s.subscriber_id, s.tenure_months
FROM subscribers AS s
LEFT JOIN recharges AS r
    ON s.subscriber_id = r.subscriber_id AND r.status = 'success'
WHERE r.recharge_id IS NULL
ORDER BY s.subscriber_id;

-- Q3: Ranking within each city
WITH spending AS (
    SELECT s.city, s.subscriber_id, SUM(r.amount_inr) AS total_recharged
    FROM subscribers AS s
    INNER JOIN recharges AS r ON s.subscriber_id = r.subscriber_id
    WHERE r.status = 'success'
    GROUP BY s.city, s.subscriber_id
)
SELECT city, subscriber_id, total_recharged,
       RANK() OVER (PARTITION BY city ORDER BY total_recharged DESC) AS spend_rank,
       DENSE_RANK() OVER (PARTITION BY city ORDER BY total_recharged DESC) AS dense_spend_rank,
       ROW_NUMBER() OVER (
           PARTITION BY city ORDER BY total_recharged DESC, subscriber_id
       ) AS city_row
FROM spending
ORDER BY city, city_row;

-- Q4: Running total for TP00010
SELECT recharge_date, recharge_id, amount_inr,
       SUM(amount_inr) OVER (ORDER BY recharge_date, recharge_id) AS running_total
FROM recharges
WHERE subscriber_id = 'TP00010' AND status = 'success'
ORDER BY recharge_date, recharge_id;
