# הורדת מחירים מישראל, בענן

חמש רשתות חוסמות גישה מחו"ל: חצי חינם, סופר-פארם, ויקטורי, קרפור ומחסני השוק. המשימה מורידה אותן כל לילה מאזור תל אביב של Google Cloud.

1. `bash cloud-job/1-test.sh` – ניסיון, בלי לשמור כלום.
2. `bash cloud-job/2-enable.sh` – הפעלה קבועה, כל לילה ב-02:40. צריך מפתח GitHub (fine-grained) למאגר הזה בלבד, עם הרשאת Contents: Read and write.

איך יודעים שהכול תקין: `STATUS.md` בראש המאגר, אחרי הריצה הראשונה.
עצירה: `gcloud scheduler jobs pause prices-nightly --location europe-west1`

אין כאן מפתחות. המפתח נשמר ב-Secret Manager בלבד.
