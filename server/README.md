# שרת שופולוגית (Oracle Cloud, Always Free)

מתקין:
- את מודל ההבנה של העוזר החכם (llama.cpp + Dicta-LM). השרת מקבל רק טקסט שאלה ומחזיר את סוג השאלה. הוא לא שומר שאלות, ומגביל כל מכשיר ל-20 שאלות ביום.
- HTTPS חינמי (Caddy + sslip.io).
- הורדה לילית של מחירי הרשתות (03:37) ועדכון האפליקציה.

הרצה על השרת (Ubuntu ARM):
```
git clone https://github.com/einav1/shopologic-config && cd shopologic-config/server && bash setup.sh
```
טוקן GitHub מדביקים רק בשרת, כשמתבקשים. הוא לא מוצג על המסך ולא נכנס לריפו.
