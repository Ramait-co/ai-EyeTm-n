# AI IT-Man — آی‌تی‌من هوشمند

سامانه عملیات شبکه و زیرساخت برای کارخانه و سازمان، مخصوص استقرار روی شبکه داخلی. راهنمای کامل نصب، راه‌اندازی و کار روزانه در [`docs/FACTORY-GUIDE-FA.md`](docs/FACTORY-GUIDE-FA.md) است. نسخه PDF آموزش قدم‌به‌قدم اوبونتو در [`docs/FACTORY-INSTALL-FA.pdf`](docs/FACTORY-INSTALL-FA.pdf) قرار دارد. داشبورد فارسی و راست‌به‌چپ است، ظاهر آن بر پایه کیت Tabler است و فایل‌های CSS/JS به‌صورت محلی داخل `public/vendor/tabler` قرار دارند تا روی شبکه داخلی بدون اینترنت هم یکسان نمایش داده شود. داشبورد به **سرور زبیکس موجود** وصل می‌شود؛ زبیکس داخل این پروژه نصب نمی‌شود.

## اجزا

1. **سرور مرکزی و داشبورد** (`server/`): FastAPI + SQLite یا PostgreSQL. موجودی تجهیزات، تعارض IP، همگام‌سازی زبیکس و مدیریت کلکتور.
2. **کلکتور سایت کارخانه** (`collector/`): سرویس سبک پایتون روی یک ماشین لینوکس داخل LAN/VLAN کارخانه. کشف ساب‌نت، سلامت، SNMP و تعارض IP را انجام می‌دهد و گزارش JSON را به سرور مرکزی می‌فرستد.

اگر هنوز کلکتور واقعی گزارش نفرستاده باشد، داشبورد به‌صورت خودکار **حالت نمونه — کارخانه نمونه آیریک** را نشان می‌دهد.

## پیش‌نیاز زبیکس

زبیکس ۷ یا ۸ از قبل روی شبکه نصب است. فقط این دو مقدار را تنظیم کنید:

- `ZABBIX_URL` مثل `https://zabbix.factory.local`
- `ZABBIX_API_TOKEN` توکن API زبیکس (در زبیکس: Users → API tokens)

همین مقادیر را می‌توانید بعداً در صفحه تنظیمات داشبورد هم وارد کنید و اتصال را آزمایش کنید.

## اجرای سریع سرور مرکزی

```bash
cp .env.example .env
# ZABBIX_URL و ZABBIX_API_TOKEN و COLLECTOR_TOKEN و DASHBOARD_TOKEN را ویرایش کنید

docker compose --profile server up -d --build
```

داشبورد: [http://SERVER_IP:8000](http://SERVER_IP:8000)

ورود به داشبورد با `DASHBOARD_TOKEN` انجام می‌شود. APIهای مدیریتی بدون این توکن پاسخ ۴۰۱ می‌دهند. توکن کلکتور فقط بعد از ورود در دسترس است.

سرور را فقط روی شبکه مدیریت کارخانه در دسترس بگذارید. در صورت امکان TLS را با `SSL_CERTFILE` و `SSL_KEYFILE` فعال کنید یا پشت reverse proxy با HTTPS قرار دهید.

اجرای محلی بدون داکر:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r server/requirements.txt pytest
cd server && python -m app.run
```

## اجرای کلکتور روی ماشین لینوکس کارخانه

کلکتور باید داخل همان VLANهایی باشد که باید اسکن شوند. حالت شبکه `host` برای دیدن ARP و ICMP لازم است.

```bash
cp .env.example .env
# CENTRAL_SERVER_URL را به آدرس سرور مرکزی بدهید
# COLLECTOR_TOKEN باید با سرور یکی باشد
# TARGET_SUBNETS و SNMP_COMMUNITY را مطابق سایت تنظیم کنید

docker compose --profile collector up -d --build
```

دسترسی‌های لازم کانتینر: `NET_RAW` و `NET_ADMIN` و شبکه host.

پس از اولین گزارش کلکتور واقعی، حالت نمونه کنار می‌رود و موجودی زنده نمایش داده می‌شود.

## همگام‌سازی با زبیکس

در داشبورد:

1. تنظیمات زبیکس را ذخیره کنید و «آزمون اتصال» را بزنید.
2. پیش‌نمایش همگام‌سازی را ببینید (`host.get` برای جلوگیری از تکرار).
3. یک تجهیز را با «افزودن به زبیکس» بفرستید یا «همگام‌سازی همه» را اجرا کنید.

میزبان تکراری بر اساس نام میزبان یا IP ساخته نمی‌شود. سوئیچ، روتر، اکسس‌پوینت، چاپگر و PLC با اینترفیس SNMP اضافه می‌شوند؛ سرور با ایجنت زبیکس.

## بسته استقرار کارخانه

```bash
bash scripts/package-factory.sh
```

خروجی `dist/ai-itman-factory-YYYYMMDD.tar.gz` است. بسته آماده نصب کارخانه در همین مسیر داخل مخزن هم قرار می‌گیرد. روی سرور مرکزی `bash scripts/install-server.sh` و روی ماشین سایت `bash scripts/install-collector.sh` را اجرا کنید.

## آزمون

```bash
pip install -r server/requirements.txt pytest
pytest -q
```

آزمون‌ها ورود گزارش کلکتور، تشخیص تعارض IP و همگام‌سازی ساختگی JSON-RPC زبیکس (`host.get` / `host.create`) را پوشش می‌دهند.
