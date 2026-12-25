<div dir="rtl">

# مدیریت موجودی انبار با معماری میکروسرویس

**فارسی** | [English](README.md)

این پروژه یک سیستم مدیریت و تحلیل موجودی برای انبارهای هوشمند است که با معماری میکروسرویس ساخته شده است. کالاها، سفارش‌ها و جابه‌جایی‌های موجودی را ثبت می‌کند، کمبود موجودی را هشدار می‌دهد و همه‌چیز را در یک داشبورد زنده نشان می‌دهد. بک‌اند با پایتون (FastAPI) و فرانت با React نوشته شده و کل سیستم روی کوبرنتیز اجرا می‌شود.

این مخزن پیاده‌سازی مقاله‌ی *A Microservice-Based Inventory Management and Analysis System for Smart Warehouses* است.

![صفحه‌ی Overview: تعداد رکوردها، هشدارهای کمبود موجودی و نمودار رکوردهای سیستم](docs/overview.png)

## امکانات

- **داشبورد زنده:** آمار، نمودارها و جدول‌ها با تغییر داده خودشان به‌روز می‌شوند.
- **کالاها، سفارش‌ها و تراکنش‌ها:** جدول‌ها جستجو و مرتب‌سازی دارند و با صدها هزار ردیف هم سریع می‌مانند.
- **هشدار کمبود موجودی:** یک سرویس مستقل موجودی را زیر نظر دارد و کمبود هر کالا را حدود یک ثانیه بعد اعلام می‌کند.
- **گزارش موجودی:** ارزش موجودی و کمبودها به تفکیک دسته، همراه با نمودار Matplotlib.
- **ورود داده:** دیتاست Online Retail با یک کلیک، یا فایل CSV و Excel خودتان. ردیف‌های ناقص، نامعتبر و تکراری کنار گذاشته می‌شوند.
- **استریم نظرات مشتریان:** نظرها مثل یک جریان زنده یکی‌یکی نمایش داده می‌شوند.
- **تحمل خطا:** چند نمونه از هر سرویس، دیتابیس‌های تکثیرشده با جایگزینی خودکار، و افزایش خودکار نمونه‌ها زیر بار.
- **آماده برای اسکنرهای IoT:** ورودی API آن آماده است، ولی هنوز دستگاهی به آن وصل نیست.

## معماری

مرورگر فقط با API Gateway حرف می‌زند. Gateway هر درخواست را به سرویس مسئول آن می‌فرستد و هیچ سرویس دیگری از بک‌اند از بیرون کلاستر در دسترس نیست.

</div>

```mermaid
flowchart TB
    UI["warehouse-ui (React)"] --> GW["api-gateway (nginx)"]
    GW --> INV[inventory-service]
    GW --> ORD[order-service]
    GW --> TRX[transaction-service]
    GW --> ALR[alert-service]
    GW --> DSH[dashboard-service]
    GW --> STR[stream-service]
    GW --> COL[load-online-retail-service]
    INV --> PG[("PostgreSQL<br/>3 instances")]
    ORD --> PG
    TRX --> PG
    ALR --> MG[("MongoDB<br/>3 members")]
    STR --> MG
    COL --> MG
```

<div dir="rtl">

### سرویس‌ها

| سرویس | وظیفه | مسیرها در Gateway | پورت داخل کلاستر |
|---|---|---|---|
| inventory-service | کالاها، موجودی و گزارش موجودی | ‎`/inventory/add`‎، ‎`/inventory/analyze`‎، ‎`/inventory/low-stock`‎، ‎`/inventory/report`‎، ‎`/inventory/report/chart.png`‎ | 8000 |
| order-service | سفارش‌ها | ‎`/orders`‎، ‎`/orders/place`‎ | 8001 |
| load-online-retail-service | جمع‌آوری داده: بارگذاری دیتاست، آپلود فایل، اسکن‌های IoT و نظرات مشتریان | ‎`/inventory/load-online-retail`‎، ‎`/inventory/upload`‎، ‎`/inventory/scan`‎، ‎`/clear-all-data`‎ | 8002 |
| dashboard-service | آمار کلی که از بقیه‌ی سرویس‌ها گرفته می‌شود | ‎`/dashboard`‎ | 8003 |
| stream-service | پخش نظرات مشتریان | ‎`/stream_data`‎ | 8004 |
| transaction-service | تاریخچه‌ی همه‌ی جابه‌جایی‌های موجودی | ‎`/transactions`‎، ‎`/transactions/add`‎، ‎`/transactions/summary`‎ | 8005 |
| alert-service | زیر نظر گرفتن موجودی و ثبت هشدار کمبود | ‎`/alerts`‎، ‎`/alerts/events`‎ | 8006 |

### داده‌ی هر سرویس

هر سرویسی که داده نگه می‌دارد، دیتابیس و کاربر خودش را دارد. سرویس‌ها فقط از طریق API به داده‌ی هم دسترسی دارند.

| سرویس | دیتابیس | داده |
|---|---|---|
| inventory-service | PostgreSQL، ‎`inventory`‎ | کالاها و تغییرات موجودی |
| order-service | PostgreSQL، ‎`orders`‎ | سفارش‌ها |
| transaction-service | PostgreSQL، ‎`transactions`‎ | تراکنش‌ها |
| alert-service | MongoDB، ‎`alerts`‎ | رویدادهای هشدار |
| load-online-retail-service | MongoDB، ‎`collector`‎ | نظرات، اسکن‌های IoT و وضعیت بارگذاری‌ها |
| stream-service | MongoDB، ‎`stream`‎ | جای فعلی استریم نظرات |

### هماهنگی داده بین سرویس‌ها

موجودی را فقط inventory-service تغییر می‌دهد. بقیه‌ی سرویس‌ها این کار را از طریق مسیرهای ‎`/internal/...`‎ از آن می‌خواهند و Gateway این مسیرها را بیرون نمی‌دهد. اگر ارتباط وسط کار قطع شود:

- هر تغییر موجودی شناسه‌ی یکتا دارد، پس تکرار درخواست آن را دو بار اعمال نمی‌کند.
- سفارشی که نتیجه‌اش معلوم نشود لغو می‌شود و موجودی‌اش برمی‌گردد.
- اگر transaction-service قطع باشد، inventory-service تراکنش‌ها را نگه می‌دارد و بعداً می‌فرستد.
- بارگذاری گروهی یا کامل ثبت می‌شود یا کامل برمی‌گردد.

تراکنش هر سفارش معمولاً کسری از ثانیه بعد از خود سفارش در لیست تراکنش‌ها دیده می‌شود.

## راه‌اندازی

این سیستم روی Docker Desktop در ویندوز ساخته و تست شده است. به این‌ها نیاز دارید:

- برنامه‌ی Docker Desktop با کوبرنتیز روشن و کلاستر از نوع **kind**
- حدود ۸ گیگابایت رم در دسترس داکر
- ابزار ‎`kubectl`‎ و پایتون ۳ (اسکریپت‌ها به پکیج اضافه نیاز ندارند)

همه‌ی دستورها را از پوشه‌ی اصلی مخزن اجرا کنید. دستورها در PowerShell ویندوز و ترمینال لینوکس و مک یکسان‌اند، مگر جایی که نسخه‌ی جدا نوشته شده باشد. اگر سیستم شما دستور ‎`python`‎ ندارد، که در لینوکس و مک رایج است، به‌جای آن ‎`python3`‎ بنویسید.

### ۱. ساخت ایمیج‌ها

</div>

```
python tools/images.py
```

<div dir="rtl">

این دستور یک رجیستری محلی راه می‌اندازد، نود کوبرنتیز را به آن وصل می‌کند و همه‌ی ایمیج‌ها را می‌سازد و در آن می‌گذارد. اگر کلاستر را Reset کردید، دوباره اجرایش کنید.

### ۲. استقرار دیتابیس‌ها

دیتابیس PostgreSQL را اپراتور CloudNativePG مدیریت می‌کند، پس اول آن نصب می‌شود:

</div>

```
kubectl apply --server-side -f https://github.com/cloudnative-pg/cloudnative-pg/releases/download/v1.31.0/cnpg-1.31.0.yaml
kubectl rollout status deployment/cnpg-controller-manager -n cnpg-system
kubectl apply -f deployment-postgres.yaml
kubectl apply -f deployment-mongo.yaml
kubectl wait --for=condition=Ready cluster/warehouse-db --timeout=300s
kubectl wait --for=condition=complete job/mongo-setup --timeout=300s
```

<div dir="rtl">

### ۳. استقرار سرویس‌ها

</div>

```
kubectl apply -R -f backend
kubectl apply -f frontend/deployment-ui.yaml
```

<div dir="rtl">

سرویس‌ها جدول‌های خودشان را هنگام شروع می‌سازند.

### ۴. روشن کردن مقیاس‌پذیری خودکار (اختیاری)

</div>

```
kubectl apply -f metrics-server.yaml
kubectl apply -f autoscaling.yaml
```

<div dir="rtl">

### ۵. باز کردن سایت

| آدرس | کاربرد |
|---|---|
| http://localhost | رابط وب |
| http://localhost:8000 | ورودی API Gateway |

با این دستور ببینید همه‌ی پادها در حال اجرا هستند:

</div>

```
kubectl get pods
```

<div dir="rtl">

## وارد کردن داده

سیستم بعد از نصب خالی است و سه راه برای پر کردن آن وجود دارد:

**دیتاست Online Retail:** در صفحه‌ی **Data tools** بارگذاری Online Retail را بزنید. این گزینه [دیتاست عمومی UCI](https://archive.ics.uci.edu/dataset/352/online+retail) با ۵۴۱٬۹۰۹ ردیف فروش را دانلود می‌کند، ردیف‌های تکراری، برگشتی‌ها و ردیف‌های نامعتبر را کنار می‌گذارد و برای هر کد یک کالا می‌سازد. نتیجه ۳٬۸۲۹ کالا، ۴٬۳۳۹ سفارش و ۵۳۰٬۳۹۱ تراکنش است.

**فایل خودتان:** در همان صفحه یک فایل ‎`.csv`‎ یا ‎`.xlsx`‎ تا ۲۰ مگابایت آپلود کنید. ستون‌های کد محصول، نام، تعداد و قیمت لازم‌اند و دسته اختیاری است. نام‌های رایج ستون‌ها، مثل ‎`sku`‎، ‎`description`‎ یا ‎`unit_price`‎، شناخته می‌شوند.

**داده‌ی ساختگی:** این اسکریپت یک سال جابه‌جایی شبیه‌سازی‌شده‌ی موجودی می‌سازد و وارد سیستم خالی می‌کند:

</div>

```
python tools/seed_dataset.py --products 5000 --transactions 500000
```

<div dir="rtl">

> **هشدار:** گزینه‌ی **Clear all data** در صفحه‌ی Data tools همه‌ی کالاها، سفارش‌ها و تراکنش‌ها را برای همیشه پاک می‌کند.

## کار با API

همه‌ی مسیرهای عمومی در ‎`http://localhost:8000`‎ در دسترس‌اند. مثلاً برای افزودن کالا:

</div>

```http
POST /inventory/add
Content-Type: application/json

{"product_code": "BOX-1", "name": "Carton box", "category": "Packing", "quantity": 20, "price": 1.5}
```

<div dir="rtl">

و برای سفارش دادن آن:

</div>

```http
POST /orders/place
Content-Type: application/json

{"customer_name": "Northgate Supplies", "product_code": "BOX-1", "quantity": 2}
```

<div dir="rtl">

لیست‌ها (‎`/inventory/analyze`‎، ‎`/inventory/low-stock`‎، ‎`/orders`‎، ‎`/transactions`‎ و ‎`/alerts`‎) صفحه‌بندی دارند و تعداد کل را در ‎`total`‎ برمی‌گردانند. این پارامترها را می‌پذیرند:

| پارامتر | معنی | پیش‌فرض |
|---|---|---|
| ‎`limit`‎ | تعداد ردیف در هر صفحه، از ۱ تا ۵۰۰ | ۵۰ |
| ‎`offset`‎ | تعداد ردیفی که از اول رد می‌شود | ۰ |
| ‎`search`‎ | متن مورد جستجو | خالی |
| ‎`sort`‎ | ستونی که مرتب‌سازی بر اساس آن است | ‎`id`‎ |
| ‎`desc`‎ | با ‎`true`‎ ترتیب نزولی می‌شود | ‎`false`‎ |

### مستندات Swagger

هر سرویس پایتون صفحه‌ی Swagger خودش را دارد که با port-forward باز می‌شود. مثلاً برای order-service:

</div>

```
kubectl port-forward service/order-service 9001:8001
```

<div dir="rtl">

سپس این آدرس را باز کنید: http://localhost:9001/docs

### اتصال اسکنر IoT

دستگاه هر اسکن را با چنین درخواستی می‌فرستد:

</div>

```http
POST /inventory/scan
Content-Type: application/json

{"device_id": "gate-1", "product_code": "BOX-1", "change": -1, "scan_id": "000123"}
```

<div dir="rtl">

مقدار مثبت ‎`change`‎ یعنی ورود به انبار و مقدار منفی یعنی خروج. فیلد ‎`scan_id`‎ اختیاری است و نمی‌گذارد درخواست تکراری دو بار حساب شود.

## تنظیمات

این متغیرهای محیطی را می‌توانید در مانیفست هر سرویس تنظیم کنید:

| متغیر | سرویس | معنی | پیش‌فرض |
|---|---|---|---|
| ‎`ALERT_THRESHOLD`‎ | alert-service | موجودی کمتر از این عدد هشدار می‌دهد | ۵ |
| ‎`CHECK_INTERVAL_SECONDS`‎ | alert-service | فاصله‌ی بررسی‌های موجودی به ثانیه | ۰٫۵ |
| ‎`LOW_STOCK_THRESHOLD`‎ | inventory-service | موجودی کمتر از این عدد در گزارش کمبود حساب می‌شود | ۱۰ |
| ‎`RETAIL_URL`‎ | load-online-retail-service | آدرس فایل Online Retail | آرشیو UCI |
| ‎`REVIEWS_URL`‎ | load-online-retail-service | آدرس فایل نظرات مشتریان | فایل Google Drive |

نام کاربری و رمز دیتابیس‌ها در بخش Secret فایل‌های ‎`deployment-postgres.yaml`‎ و ‎`deployment-mongo.yaml`‎ است.

> **مهم:** این مانیفست‌ها برای کلاستر محلی نوشته شده‌اند. قبل از استفاده در جای دیگر، رمز دیتابیس‌ها را عوض کنید و گزینه‌ی ‎`--kubelet-insecure-tls`‎ را از ‎`metrics-server.yaml`‎ بردارید. ورود کاربر برای API پیاده نشده است، پس آن را به همین شکل روی اینترنت نگذارید.

## مقیاس‌پذیری و دسترس‌پذیری

- **سرویس‌ها:** هر سرویس سه نمونه با محدودیت CPU و رم دارد. با ‎`autoscaling.yaml`‎، هفت سرویس با بالا رفتن مصرف CPU تا شش نمونه زیاد می‌شوند و چند دقیقه بعد از کم شدن بار برمی‌گردند. رابط وب و load-online-retail-service روی سه نمونه می‌مانند. وضعیت لحظه‌ای را با ‎`kubectl get hpa --watch`‎ ببینید.
- **دیتابیس PostgreSQL:** سه نمونه دارد و هر نوشتن فقط وقتی تأیید می‌شود که نمونه‌ی دومی هم آن را گرفته باشد.
- **دیتابیس MongoDB:** یک replica set با سه عضو است.

اگر نمونه‌ی اصلی یک دیتابیس از کار بیفتد، نمونه‌ی دیگری خودکار جایش را می‌گیرد. ولی Docker Desktop به‌صورت پیش‌فرض یک نود دارد و اگر خود آن نود از کار بیفتد، همه‌چیز متوقف می‌شود.

## تست‌ها

### بک‌اند

تست‌ها ایمیج‌های واقعی سرویس‌ها را با دیتابیس‌های جدا و موقت اجرا می‌کنند و به داده‌ی شما دست نمی‌زنند. اول ایمیج‌ها را بسازید (مرحله‌ی ۱ راه‌اندازی).

</div>

```
docker compose -f tests/docker-compose.yml run --rm --build tests
docker compose -f tests/docker-compose.yml down
```

<div dir="rtl">

برای اجرای فقط تست‌هایی که به سرویس‌ها نیاز ندارند (چند ثانیه):

</div>

```
docker compose -f tests/docker-compose.yml run --rm --build --no-deps unit
```

<div dir="rtl">

### فرانت

</div>

```
docker build --target test -t warehouse-ui-tests frontend
docker run --rm warehouse-ui-tests
```

<div dir="rtl">

### قطعی دیتابیس

این تست‌ها روی سیستم در حال اجرا انجام می‌شوند. نمونه‌ی اصلی دیتابیس را زیر بار از کار می‌اندازند و بررسی می‌کنند که سیستم به کار برگردد. تست PostgreSQL گم نشدن سفارش‌های تأییدشده را هم بررسی می‌کند. در این چند ثانیه سایت خطا می‌دهد.

</div>

```
python tests/failover.py postgres
python tests/failover.py mongo
```

<div dir="rtl">

## تست بار با Apache JMeter

این تست ۱۰۰ کاربر را به مدت یک ساعت شبیه‌سازی می‌کند. هر کاربر هر ۰٫۶۷ ثانیه یک تراکنش می‌فرستد که در مجموع حدود ۵۴۰٬۰۰۰ تراکنش می‌شود. نیمی از آن‌ها سفارش و نیمی تراکنش موجودی هستند.

**ویندوز (PowerShell)**

</div>

```powershell
docker build -t warehouse-jmeter loadtest
mkdir loadtest/results/my-run
docker run --rm --add-host host.docker.internal:host-gateway -v "${PWD}/loadtest/results/my-run:/out" warehouse-jmeter -l /out/results.jtl -j /out/jmeter.log -e -o /out/report "-Jusers=100" "-Jinterval=0.6667" "-Jduration=3600" "-Jrun=my-run"
python loadtest/summary.py loadtest/results/my-run
```

<div dir="rtl">

**لینوکس و مک**

</div>

```bash
docker build -t warehouse-jmeter loadtest
mkdir -p loadtest/results/my-run
docker run --rm --add-host host.docker.internal:host-gateway -v "${PWD}/loadtest/results/my-run:/out" warehouse-jmeter -l /out/results.jtl -j /out/jmeter.log -e -o /out/report "-Jusers=100" "-Jinterval=0.6667" "-Jduration=3600" "-Jrun=my-run"
python3 loadtest/summary.py loadtest/results/my-run
```

<div dir="rtl">

گزارش کامل در ‎`loadtest/results/my-run/report/index.html`‎ است. برای تغییر بار از گزینه‌های ‎`-Jusers`‎، ‎`-Jinterval`‎ (فاصله‌ی دو تراکنش یک کاربر به ثانیه)، ‎`-Jduration`‎ و ‎`-Jramp`‎ (هر دو به ثانیه) و ‎`-Jproducts`‎ استفاده کنید. برای اجرای بعدی نام پوشه را عوض کنید، چون JMeter روی گزارش قبلی نمی‌نویسد.

تست بار روی دیتابیس اصلی می‌نویسد. کد همه‌ی کالاهایش با ‎`JMT-`‎ شروع می‌شود و بعد از تست این‌طور پاک می‌شوند:

</div>

```
python tools/remove_test_rows.py JMT-
```

<div dir="rtl">

### نتایج اندازه‌گیری

اجرای کامل یک‌ساعته و دو اجرای کوتاه، روی یک نود Docker Desktop با ۷٫۶ گیگابایت رم و حدود ۵۰۰٬۰۰۰ تراکنش از قبل ذخیره‌شده:

| بار | مدت | تراکنش | توان عملیاتی | میانگین پاسخ | صدک ۹۵ | خطا |
|---|---|---|---|---|---|---|
| ۱۰۰ کاربر، هر کدام یک تراکنش در هر ۰٫۶۷ ثانیه | ۱ ساعت | ۵۳۹٬۰۴۱ | ۱۵۰ در ثانیه | ۳۳ میلی‌ثانیه | ۵۷ میلی‌ثانیه | ۰ |
| ۱٬۰۰۰ کاربر هم‌زمان، هر کدام یک تراکنش در هر ۶٫۶۷ ثانیه | ۷۵ ثانیه | ۱۰٬۷۰۶ | ۱۴۲ در ثانیه | ۲۵ میلی‌ثانیه | ۴۵ میلی‌ثانیه | ۰ |
| ۵۰ کاربر بدون مکث | ۴۵ ثانیه | ۱۶٬۴۳۷ | ۳۶۴ در ثانیه | ۱۳۴ میلی‌ثانیه | ۲۶۱ میلی‌ثانیه | ۰ |

در اجرای یک‌ساعته، ۹۹٪ درخواست‌ها در حدود ۸۹ میلی‌ثانیه یا کمتر پاسخ گرفتند و کندترین پاسخ ۵۲۲ میلی‌ثانیه بود. بعد از تست، موجودی هر ۲۰۰ کالای آزمایشی دقیقاً با تراکنش‌هایش یکی بود و همه‌ی ۲۶۹٬۵۴۶ سفارش تأییدشده در فهرست تراکنش‌ها ثبت شده بودند.

خلاصه‌ی این اجرا در ‎[`summary.txt`](loadtest/results/one-hour/summary.txt)‎ است. گزارش JMeter با نمودارهایش در ‎`loadtest/results/one-hour/report`‎ قرار دارد. بعد از clone فایل ‎`index.html`‎ آن را در مرورگر باز کنید، چون گیت‌هاب فقط کد آن را نشان می‌دهد.

در اجرای ۱٬۰۰۰ کاربر هم‌زمان، کندترین پاسخ ۴۱۸ میلی‌ثانیه بود و هشدارهای کمبود موجودی حداکثر در ۰٫۵۵ ثانیه رسیدند.

در تست قطعی PostgreSQL، ثبت سفارش جدید حدود ۱۶ ثانیه رد می‌شد و هیچ‌کدام از ۲٬۴۰۵ سفارش تأییدشده گم نشد.

## دستورهای پرکاربرد

استقرار تغییر یک سرویس (برای ایمیج نام پوشه و برای استقرار نام سرویس را بنویسید):

</div>

```
python tools/images.py order_service
kubectl rollout restart deployment order-service
```

<div dir="rtl">

دیدن لاگ یک سرویس:

</div>

```
kubectl logs -f deployment/order-service
```

<div dir="rtl">

حذف یک سرویس از کلاستر:

</div>

```
kubectl delete -f backend/order_service/order-service.yaml
```

<div dir="rtl">

## ساختار پروژه

| مسیر | محتوا |
|---|---|
| ‎`backend/`‎ | یک پوشه برای هر سرویس، شامل کد، Dockerfile و مانیفست کوبرنتیز |
| ‎`frontend/`‎ | برنامه‌ی React |
| ‎`deployment-postgres.yaml`‎، ‎`deployment-mongo.yaml`‎ | دیتابیس‌ها، کاربرها و رمزها |
| ‎`autoscaling.yaml`‎، ‎`metrics-server.yaml`‎ | مقیاس‌پذیری خودکار |
| ‎`tools/`‎ | اسکریپت‌های ساخت ایمیج، ساخت داده و پاک کردن ردیف‌های آزمایشی |
| ‎`tests/`‎ | تست‌های بک‌اند و تست قطعی دیتابیس |
| ‎`loadtest/`‎ | سناریوی JMeter و اسکریپت خلاصه‌ی نتایج |

</div>
