"""English text: growth. Keys are the Ukrainian source strings."""

from __future__ import annotations

EN: dict[str, str] = {
    # app_customers.html
    "Воронка клієнтів з записів і замовлень. Зовнішню CRM можна підключити окремо в «Інтеграції».": (
        "A customer funnel built from appointments and orders. You can connect an external CRM "
        "separately under “Integrations”."
    ),
    "Пошук": "Search",
    "Імʼя, телефон або email": "Name, phone or email",
    "Знайти": "Find",
    "Аддон +50 грн/міс": "Add-on +50 UAH/month",
    (
        "Картка клієнта, етапи «нові → в роботі → постійні» і задачі «передзвонити». Пробний період "
        "уже містить CRM; після нього увімкніть аддон у підписці — або користуйтесь лише KeyCRM / Bitrix."
    ): (
        "Customer card, stages “new → in progress → regular” and “call back” tasks. The trial already "
        "includes the CRM; after it, turn on the add-on in your subscription, or use KeyCRM / Bitrix only."
    ),
    "Увімкнути OpenSlot CRM": "Turn on OpenSlot CRM",
    "Зовнішня інтеграція": "External integration",
    "Контакти": "Contacts",
    "Імʼя": "Name",
    "Телефон": "Phone",
    "Теги": "Tags",
    "Етап": "Stage",
    "Порожньо": "Empty",
    # CRM stages (labels come from app.services.customers.CRM_STAGES)
    "Нові": "New",
    "В роботі": "In progress",
    "Постійні": "Regular",
    "Неактивні": "Inactive",
    # app_customer.html
    "← Воронка": "← Funnel",
    "Картка клієнта: контакт, історія й задачі.": "Customer card: contact, history and tasks.",
    "Контакт": "Contact",
    "Джерело: {source}": "Source: {source}",
    "Нагадування в Telegram:": "Telegram reminders:",
    "підключено": "connected",
    "не підключено": "not connected",
    (
        "клієнт записався з сайту без бота. Попросіть відкрити бота закладу або надішліть "
        "посилання зі сторінки успіху запису."
    ): (
        "the customer booked from the website without the bot. Ask them to open the business's bot, "
        "or send them the link from the booking success page."
    ),
    "Написати / зателефонувати": "Message / call",
    "Зберегти етап": "Save stage",
    "Нотатки": "Notes",
    "Зберегти картку": "Save card",
    "Задачі": "Tasks",
    "Нова задача": "New task",
    "Передзвонити": "Call back",
    "Термін": "Due date",
    "Додати": "Add",
    "Готово": "Done",
    "Записи": "Appointments",
    "Коли": "When",
    "Послуга": "Service",
    "Статус": "Status",
    "Ще немає записів.": "No appointments yet.",
    "Замовлення": "Orders",
    "Сума": "Total",
    "грн": "UAH",
    "Ще немає замовлень.": "No orders yet.",
    # app_crm.html
    "Інтеграції CRM": "CRM integrations",
    "+50 грн/міс": "+50 UAH/month",
    (
        "Нові записи й замовлення йдуть у вашу CRM: українські сервіси, Bitrix, HubSpot, Slack, "
        "Telegram або універсальний webhook. Вбудована воронка — окремо:"
    ): (
        "New appointments and orders go to your CRM: Ukrainian services, Bitrix, HubSpot, Slack, "
        "Telegram or a universal webhook. The built-in funnel is separate:"
    ),
    "CRM-інтеграція доступна з тарифу Pro. У пробному періоді вона вже увімкнена.": (
        "CRM integration is available on the Pro plan. It is already on during the trial."
    ),
    "Надсилати події в CRM": "Send events to the CRM",
    "Система": "System",
    "URL webhook / endpoint": "Webhook / endpoint URL",
    "API-ключ / токен (опційно)": "API key / token (optional)",
    "залишити поточний": "keep current",
    "секрет": "secret",
    "Для більшості систем OpenSlot формує нативний payload (ліда / контакт / повідомлення).": (
        "For most systems OpenSlot builds a native payload (lead / contact / message)."
    ),
    "Універсальний webhook, Zapier, Make і n8n отримують JSON": (
        "The universal webhook, Zapier, Make and n8n receive JSON"
    ),
    "Зберегти": "Save",
    "Відкрити клієнтів": "Open customers",
    "Що саме відправляється": "What exactly is sent",
    "новий запис: імʼя, телефон, послуга, час": "new appointment: name, phone, service, time",
    "замовлення з каталогу: позиції, сума, стіл / доставка": (
        "catalogue order: items, total, table / delivery"
    ),
    "текст": "text",
    # CRM provider groups, names and hints (from app.services.crm)
    "Україна": "Ukraine",
    "СНД": "CIS",
    "HoReCa": "HoReCa",
    "Облік": "Accounting",
    "Міжнародні": "International",
    "Автоматизація": "Automation",
    "Сповіщення": "Notifications",
    "Таблиці": "Spreadsheets",
    "Універсальний webhook (JSON)": "Universal webhook (JSON)",
    "Telegram-чат / група": "Telegram chat / group",
    "Токен бота": "Bot token",
    "HTTP-сервіс 1С": "1C HTTP service",
    "OpenSlot надішле JSON {event, business, payload}. Підійде для власного бекенду.": (
        "OpenSlot will send JSON {event, business, payload}. Suits your own backend."
    ),
    "Вставте Catch Hook URL. Далі з'єднайте з будь-якою CRM у Zapier.": (
        "Paste the Catch Hook URL. Then connect it to any CRM in Zapier."
    ),
    "Custom webhook у сценарії Make. Тіло — JSON події OpenSlot.": (
        "Custom webhook in a Make scenario. The body is the OpenSlot event JSON."
    ),
    "Webhook node у n8n. Можна розкласти подію на Bitrix, Sheets, Notion тощо.": (
        "Webhook node in n8n. You can route the event to Bitrix, Sheets, Notion and so on."
    ),
    "Webhook URL з Pabbly — далі маршрутизуйте в CRM або таблицю.": (
        "Webhook URL from Pabbly; then route it to a CRM or a spreadsheet."
    ),
    "Incoming webhook або API URL KeyCRM. OpenSlot надішле ліда/замовлення з ім'ям і телефоном.": (
        "KeyCRM incoming webhook or API URL. OpenSlot will send a lead/order with name and phone."
    ),
    "Webhook KeepinCRM. Подія стане лідом із контактом клієнта.": (
        "KeepinCRM webhook. The event becomes a lead with the customer's contact."
    ),
    "Form/webhook SalesDrive. Поля name, phone, comment, products.": (
        "SalesDrive form/webhook. Fields: name, phone, comment, products."
    ),
    "URL прийому заявок LP-CRM. OpenSlot відправить ім'я, телефон і коментар.": (
        "LP-CRM order intake URL. OpenSlot will send the name, phone and comment."
    ),
    "Webhook або inbound API Salesap. Корисний для сервісних компаній.": (
        "Salesap webhook or inbound API. Useful for service companies."
    ),
    "Incoming webhook OneBox. Запис/замовлення стане завданням або угодою.": (
        "OneBox incoming webhook. An appointment/order becomes a task or a deal."
    ),
    "Webhook WireCRM для нових лідів із публічної сторінки або бота.": (
        "WireCRM webhook for new leads from the public page or the bot."
    ),
    "Webhook навчальних центрів AlfaCRM: ім'я, телефон, коментар про запис.": (
        "AlfaCRM learning-centre webhook: name, phone, a comment about the appointment."
    ),
    "Incoming webhook HelpCrunch. Зручно, якщо вже ведете листування там.": (
        "HelpCrunch incoming webhook. Handy if you already keep conversations there."
    ),
    "Webhook SendPulse. Контакт потрапить у CRM/розсилки.": (
        "SendPulse webhook. The contact goes to the CRM/mailings."
    ),
    "Inbound webhook Bitrix24. Якщо URL без методу — OpenSlot викличе crm.lead.add.": (
        "Bitrix24 inbound webhook. If the URL has no method, OpenSlot will call crm.lead.add."
    ),
    "Unsorted / incoming webhook amoCRM або Kommo. Або прокладіть через Zapier.": (
        "amoCRM or Kommo unsorted / incoming webhook. Or route it through Zapier."
    ),
    "Webhook Creatio. Ліда буде створено з коментарем про запис чи замовлення.": (
        "Creatio webhook. A lead will be created with a comment about the appointment or order."
    ),
    "Webhook або JSON API МойСклад. Для магазинів із обліком залишків.": (
        "MoySklad webhook or JSON API. For shops that track stock."
    ),
    "Webhook Dilovod для замовлень інтернет-магазину.": "Dilovod webhook for online shop orders.",
    "Webhook Poster. Підходить кафе, які вже ведуть меню в Poster.": (
        "Poster webhook. Suits cafes that already keep their menu in Poster."
    ),
    "Webhook або middleware iiko. Замовлення зі столика піде як коментар/ліда.": (
        "iiko webhook or middleware. A table order goes in as a comment/lead."
    ),
    "HTTP-сервіс 1С або BAS. OpenSlot надішле JSON замовлення/запису.": (
        "1C or BAS HTTP service. OpenSlot will send the order/appointment JSON."
    ),
    "Forms API або Incoming webhook. Якщо URL — /crm/v3/objects/contacts, ключ іде як Bearer.": (
        "Forms API or incoming webhook. If the URL is /crm/v3/objects/contacts, the key is sent as a Bearer token."
    ),
    "API URL осіб/угод Pipedrive. Токен можна додати в URL або в поле ключа.": (
        "Pipedrive persons/deals API URL. You can put the token in the URL or in the key field."
    ),
    "Webhook Zoho CRM. Поля Last_Name, Phone, Description.": (
        "Zoho CRM webhook. Fields: Last_Name, Phone, Description."
    ),
    "Webhook Freshsales. Контакт + примітка про подію OpenSlot.": (
        "Freshsales webhook. A contact plus a note about the OpenSlot event."
    ),
    "Webhook Close.com. Ліда з телефоном і нотаткою.": "Close.com webhook. A lead with phone and note.",
    "Web-to-Lead або inbound webhook Salesforce.": "Salesforce Web-to-Lead or inbound webhook.",
    "Через Make/Zapier або власний proxy. JSON події можна писати в базу Notion.": (
        "Via Make/Zapier or your own proxy. The event JSON can be written to a Notion database."
    ),
    "Incoming Webhook Slack: у канал прийде текст про новий запис або замовлення.": (
        "Slack incoming webhook: the channel gets a text about a new appointment or order."
    ),
    "У URL — chat_id (наприклад -100…), у ключі — токен бота. OpenSlot викличе sendMessage.": (
        "Put the chat_id (for example -100…) in the URL and the bot token in the key. "
        "OpenSlot will call sendMessage."
    ),
    "URL вебзастосунку Apps Script doPost. Рядок додасться в таблицю.": (
        "Apps Script web app doPost URL. A row will be added to the sheet."
    ),
    # app_reviews.html
    "Відгуки": "Reviews",
    "Соціальний доказ": "Social proof",
    "Відгуки клієнтів": "Customer reviews",
    "Кожен відгук спочатку потрапляє на модерацію. Публікуються лише ті, які ви схвалили.": (
        "Every review is moderated first. Only the ones you approve are published."
    ),
    "Як це бачить клієнт": "How customers see it",
    "Публікація відгуків доступна з тарифу Basic.": "Publishing reviews is available on the Basic plan.",
    "Оновити тариф": "Upgrade plan",
    "Рейтинг на сторінці запису": "Rating on the booking page",
    "{count} опублікованих": "{count} published",
    "Ще немає опублікованих відгуків": "No published reviews yet",
    "Попросіть 3–5 постійних клієнтів залишити відгук — це найшвидший спосіб підняти конверсію сторінки.": (
        "Ask 3–5 regular customers to leave a review; it is the fastest way to raise the page's conversion."
    ),
    "Зібрати відгуки": "Collect reviews",
    "Надішліть це посилання клієнту після візиту — форма відгуку відкриється внизу сторінки запису.": (
        "Send this link to the customer after the visit; the review form opens at the bottom of the booking page."
    ),
    "Посилання на форму відгуку": "Link to the review form",
    "Копіювати": "Copy",
    "Найкращий момент — за 1–2 години після візиту, поки враження свіже.": (
        "The best moment is 1–2 hours after the visit, while the impression is fresh."
    ),
    "Усі відгуки": "All reviews",
    "Оцінка {rating} з 5": "Rating {rating} out of 5",
    "Опубліковано": "Published",
    "Приховано": "Hidden",
    "На модерації": "Awaiting moderation",
    "Відповідь власника": "Owner's reply",
    "Дякуємо! Чекаємо знову": "Thank you! See you again",
    "Опублікувати": "Publish",
    "Приховати": "Hide",
    "Видалити": "Delete",
    "Відгуків ще немає": "No reviews yet",
    "Коли клієнт залишить відгук, він зʼявиться тут на модерації.": (
        "When a customer leaves a review, it will appear here for moderation."
    ),
    # app_portfolio.html
    "Портфоліо": "Portfolio",
    "Галерея робіт": "Gallery of work",
    "Фото робіт показуються на сторінці запису перед вибором послуги — клієнт бачить результат, а не лише прайс.": (
        "Photos of your work appear on the booking page before the customer picks a service, "
        "so they see the result, not just a price list."
    ),
    "Переглянути сторінку": "View page",
    "Портфоліо доступне з тарифу Basic.": "The portfolio is available on the Basic plan.",
    "Додати роботу": "Add work",
    "Використано {used} з {limit} · JPG, PNG або WEBP до {mb} МБ.": (
        "Used {used} of {limit} · JPG, PNG or WEBP up to {mb} MB."
    ),
    "Зображення": "Image",
    "Підпис": "Caption",
    "Наприклад: складне фарбування, 4 години": "For example: complex colouring, 4 hours",
    "Завантажити": "Upload",
    "Ваші роботи": "Your work",
    "Робота": "Work",
    "Без підпису": "No caption",
    "Портфоліо порожнє": "The portfolio is empty",
    "Додайте 3–6 найкращих робіт — це найсильніший аргумент для нового клієнта.": (
        "Add your 3–6 best pieces; it is the strongest argument for a new customer."
    ),
    # app_team.html
    "Команда": "Team",
    "Власник керує підпискою. Адміністратор налаштовує заклад. Співробітник працює із записами й замовленнями.": (
        "The owner manages the subscription. The administrator configures the business. "
        "Staff work with appointments and orders."
    ),
    "Хто має доступ": "Who has access",
    "Місць: {used} з {max}.": "Seats: {used} of {max}.",
    "Власник": "Owner",
    "Адміністратор": "Administrator",
    "Співробітник": "Staff",
    "Учасник": "Member",
    "Прибрати з проєкту?": "Remove from the project?",
    "Прибрати": "Remove",
    "Очікують реєстрації": "Awaiting registration",
    "Посилання:": "Link:",
    "Запросити людину": "Invite a person",
    "Якщо акаунт уже є — доступ з’явиться одразу. Якщо ні — надішліть посилання зі списку зліва.": (
        "If the account already exists, access appears straight away. If not, send the link from the list on the left."
    ),
    "Роль": "Role",
    "Додати в проєкт": "Add to project",
    "На цьому тарифі в проєкті лише власник. Команду відкриває": (
        "On this plan the project has only the owner. Teams are unlocked by"
    ),
    "і вище (пробний період уже дає Pro).": "and above (the trial already gives Pro).",
    "Відкрити тарифи": "View plans",
    "Запрошувати може власник або адміністратор.": "Only the owner or an administrator can invite people.",
    # app_projects.html
    "Проєкти": "Projects",
    "Кабінет": "Dashboard",
    "Кожен проєкт — окремий заклад зі своєю вітриною, підпискою й командою. Перемикайтесь у бічній панелі.": (
        "Each project is a separate business with its own storefront, subscription and team. "
        "Switch between them in the sidebar."
    ),
    "Ваші проєкти": "Your projects",
    "зараз відкрито": "currently open",
    "Відкрити": "Open",
    "Ще немає проєктів.": "No projects yet.",
    "Новий проєкт": "New project",
    "Назва, яку побачать клієнти. Новий проєкт — онлайн-запис для майстрів.": (
        "The name customers will see. A new project is online booking for specialists."
    ),
    "Назва": "Name",
    "Наприклад, Студія на Подолі": "For example, Podil Studio",
    "Магазин і кафе / ресторан —": "Shop and cafe / restaurant —",
    "скоро": "coming soon",
    "Створити проєкт": "Create project",
    "Підвищити тариф": "Upgrade plan",
    "Зараз у вас {count} власних проєктів.": "You currently own {count} projects.",
    # app_waitlist.html
    "Лист очікування": "Waitlist",
    "Не втрачені клієнти": "Customers you won't lose",
    "Коли вільних слотів немає, клієнт залишає контакт і чекає вільного вікна. Звільнилось місце — телефонуєте першому в списку.": (
        "When there are no free slots, the customer leaves their contact and waits for an opening. "
        "When a slot frees up, you call the first person on the list."
    ),
    "Лист очікування доступний з тарифу Pro.": "The waitlist is available on the Pro plan.",
    "Заявки": "Requests",
    "Клієнт": "Customer",
    "Бажана дата": "Preferred date",
    "Коментар": "Comment",
    "Статус заявки": "Request status",
    "Очікує": "Waiting",
    "Звʼязались": "Contacted",
    "Закрито": "Closed",
    "Оновити": "Update",
    "Заявок немає": "No requests",
    "Форма зʼявляється клієнту автоматично, коли на обраний день немає вільних слотів.": (
        "The form appears to the customer automatically when there are no free slots on the chosen day."
    ),
}
