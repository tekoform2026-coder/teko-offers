"""
Език на интерфейса: български (по подразбиране) и английски (потребителят, 17.11.2026).

t("текст на български", **стойности) връщa текста на избрания език; ключът е българският текст,
така че непреведен текст се показва на български. Стойностите се вмъкват с {име}.
Документите (PDF, Word оферта, Excel) и данните (имена на елементи, бележки от Gemini) остават на български.
Езикът се избира с флагчетата горе вдясно (language_switch) и се пази в адреса (?lang=en) - остава след F5.
"""
from urllib.parse import quote

import streamlit as st

LANGUAGES = ("bg", "en")
LANG_LABELS = {"bg": "БГ", "en": "EN"}


def lang():
    try:
        return st.session_state.get("lang", "bg")
    except Exception:  # noqa: BLE001 - без Streamlit (тестовете) - български
        return "bg"


def t(text, **values):
    """Текстът на избрания език; стойностите се вмъкват с {име}."""
    if lang() == "en":
        text = EN.get(text, text)
    return text.format(**values) if values else text


# Имената на артикулите от сметката (панели и аксесоари) - само за показване на екрана
_ITEM_WORDS = [("Вътрешен ъгъл", "Internal corner"), ("Външен ъгъл", "External corner"), ("Ръкохватка", "Handle"),
               ("Ригел", "Alignment waling"), ("Вертикализатор", "Pull push prop"), ("Шпилка", "Tie rod"),
               ("Гайка", "Nut"),
               ("Компенсатор", "Compensator"), ("(зад дъските)", "(behind the boards)"), ("(полегнал)", "(horizontal)"), ("вътре ", "inside "), (" см", " cm"),
               ("бр.", "pcs")]


def t_item(text):
    """Име на артикул или размери от сметката на избрания език („Ригел AW 200“ -> „Alignment waling AW 200“)."""
    text = str(text)
    if lang() == "en":
        for bg, en in _ITEM_WORDS:
            text = text.replace(bg, en)
    return text


def init_language():
    """Езикът от адреса (?lang=en) при първото пускане на сесията."""
    if "lang" not in st.session_state:
        st.session_state["lang"] = st.query_params.get("lang", "bg")
        if st.session_state["lang"] not in LANGUAGES:
            st.session_state["lang"] = "bg"


def _switched():
    chosen = st.session_state.get("lang_switch")
    if chosen is None:  # повторен клик върху избрания език го маха - връща се
        st.session_state["lang_switch"] = lang()
        return
    st.session_state["lang"] = chosen
    st.query_params["lang"] = chosen


def _flag(svg):
    return "url(\"data:image/svg+xml," + quote(svg) + "\")"


FLAG_BG = _flag("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 5 3'><rect width='5' height='3' fill='#fff'/>"
                "<rect y='1' width='5' height='1' fill='#00966E'/><rect y='2' width='5' height='1' fill='#D62612'/></svg>")
FLAG_GB = _flag("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 60 30'><clipPath id='c'>"
                "<path d='M30,15h30v15zv15h-30zh-30v-15zv-15h30z'/></clipPath><path d='M0,0v30h60v-30z' fill='#012169'/>"
                "<path d='M0,0L60,30M60,0L0,30' stroke='#fff' stroke-width='6'/>"
                "<path d='M0,0L60,30M60,0L0,30' clip-path='url(#c)' stroke='#C8102E' stroke-width='4'/>"
                "<path d='M30,0v30M0,15h60' stroke='#fff' stroke-width='10'/>"
                "<path d='M30,0v30M0,15h60' stroke='#C8102E' stroke-width='6'/></svg>")


def language_switch():
    """Флагчетата БГ / EN; изборът презарежда страницата на новия език."""
    st.markdown(f"""
        <style>
        .st-key-lang_switch button p::before {{content: ""; display: inline-block; width: 21px; height: 14px;
            margin-right: 6px; vertical-align: -2px; background-size: cover; border: 1px solid #d0d5dd;}}
        .st-key-lang_switch button:nth-of-type(1) p::before {{background-image: {FLAG_BG};}}
        .st-key-lang_switch button:nth-of-type(2) p::before {{background-image: {FLAG_GB};}}
        .st-key-lang_bar {{margin-bottom: -6px;}}
        </style>
    """, unsafe_allow_html=True)
    if "lang_switch" not in st.session_state:
        st.session_state["lang_switch"] = lang()
    with st.container(key="lang_bar", horizontal=True, horizontal_alignment="right"):
        st.segmented_control("Език / Language", options=LANGUAGES, format_func=LANG_LABELS.get,
                             key="lang_switch", on_change=_switched, label_visibility="collapsed")


EN = {
    # Страница и горна лента
    "TEKO - Вертикален Кофраж и Оферти": "TEKO - Vertical Formwork and Offers",
    "🔒 Вход в системата TEKO": "🔒 Sign in to TEKO",
    "🔑 Въведете парола за достъп:": "🔑 Enter the access password:",
    "Вход": "Sign in",
    "❌ Грешна парола! Опитайте отново.": "❌ Wrong password! Please try again.",
    "Запомни този компютър ({d} дни)": "Remember this computer ({d} days)",
    "Следващия път влизате направо, без парола. Не отмятайте на чужд компютър. Изход - с бутона „🚪 Изход“ в "
    "страничното меню; при смяна на паролата всички запомнени компютри се изписват сами.":
        "Next time you go straight in, without a password. Do not tick it on someone else's computer. Sign out "
        "with the “🚪 Sign out” button in the sidebar; changing the password signs out all remembered computers.",
    "🚪 Изход": "🚪 Sign out",
    "💶 Цени в Excel: {n} артикула": "💶 Prices in Excel: {n} items",
    " (заредени на {d})": " (loaded on {d})",
    "💶 Няма заредени цени - колоната „Ед. Цена“ в Excel е празна (попълва се на ръка).":
        "💶 No prices loaded - the “Unit price” column in Excel is empty (filled in by hand).",
    "⚠️ Цените не са записани в архива: {error}": "⚠️ The prices were not saved to the archive: {error}",
    "💶 Цени от Excel": "💶 Prices from Excel",
    "Excel с цени („1. Оферта – софтуер.xlsx“ - колони Елемент и Ед. Цена):":
        "Excel with prices (“1. Оферта – софтуер.xlsx” - columns Item and Unit price):",
    "📥 Зареди цените": "📥 Load the prices",
    "Заменя всички цени с тези от файла и ги записва - важат за всички проекти.":
        "Replaces all prices with those from the file and saves them - they apply to all projects.",
    "Във файла няма цени под „Ед. Цена“.": "The file has no prices under “Unit price”.",
    "✅ Заредени {n} цени от Excel. Създайте Excel наново.": "✅ Loaded {n} prices from Excel. Create the Excel again.",
    "Изход от приложението; ако компютърът е запомнен - забравя го.":
        "Sign out of the app; if this computer is remembered, it is forgotten.",
    "ТЕКО Система за кофражно планиране": "TEKO formwork planning system",
    "ТЕКО България ООД": "TEKO Bulgaria Ltd.",
    "⚙️ Настройки": "⚙️ Settings",
    "Въведете Gemini API Key:": "Enter the Gemini API Key:",
    "🔑 API Ключът е зареден!": "🔑 The API key is loaded!",

    # Проекти
    "Проекти": "Projects",
    "Нов проект": "New project",
    "Име на проекта:": "Project name:",
    "Клиент:": "Client:",
    "Дата:": "Date:",
    "Създай и отвори": "Create and open",
    "Архивът в Google не е достъпен ({error}). Проектите се пазят само докато страницата е отворена.":
        "The Google archive is not available ({error}). Projects are kept only while the page is open.",
    "Без архив (няма ключ за Google в secrets): проектите се губят при презареждане.":
        "No archive (no Google key in secrets): projects are lost when the page is reloaded.",
    "Списъкът не може да се зареди от Google: {error}": "The list cannot be loaded from Google: {error}",
    "Презаредете страницата (F5). Проектът е създаден и записан, но не можа да се отвори веднага, защото бутонът "
    "„Създай и отвори“ беше натиснат твърде бързо след въвеждането на името. Следващия път изчакайте 2-3 секунди, "
    "преди да натиснете бутона.":
        "Reload the page (F5). The project was created and saved, but could not be opened right away because "
        "“Create and open” was clicked too soon after typing the name. Next time wait 2-3 seconds before clicking.",
    "ℹ️ Няма проекти. Натиснете „Нов проект“.": "ℹ️ No projects yet. Click “New project”.",
    "Име": "Name",
    "Клиент": "Client",
    "Дата": "Date",
    "Последна промяна": "Last modified",
    "Действия": "Actions",
    "Дублирай": "Duplicate",
    "Потвърди": "Confirm",
    "Проектът се маха от списъка (в архива остава с отметка „Изтрит“).":
        "The project is removed from the list (it stays in the archive marked “deleted”).",
    "Изтрий": "Delete",
    "✏️ Промени": "✏️ Edit",
    "Промяна на името на проекта, клиента (възложителя) и датата.":
        "Change the project name, the client (employer) and the date.",
    "Клиент (възложител):": "Client (employer):",
    "Запази": "Save",
    "← Проекти": "← Projects",
    "Записва таблицата и се връща към списъка с проекти.": "Saves the table and returns to the project list.",

    # Табове
    "📐 Чертеж и Редактиране": "📐 Drawing and Editing",
    "🧱 Кофражни Елементи и Панели TEKO": "🧱 Formwork Elements and TEKO Panels",
    "📄 PDF Чертежи": "📄 PDF Drawings",
    "📄 Оферта": "📄 Offer",
    "📦 Складова наличност": "📦 Stock",
    "🏗️ 3D план": "🏗️ 3D Plan",
    "✏️ Таблица с кофражни елементи": "✏️ Formwork elements table",
    "2. Таблица с кофражни елементи": "2. Formwork elements table",
    "🔗 Обединени елементи": "🔗 Merged elements",
    "🔗 {name} - {n} части": "🔗 {name} - {n} parts",
    "Частите на всеки обединен елемент - за промяна на дължините и дебелините. Изтрито име в „🔗 Обединен елемент“ - "
    "частта става отделен елемент. Местата на частите - в 3D плана (таб 1).":
        "The parts of each merged element - to change the lengths and thicknesses. A deleted name in "
        "“🔗 Merged element” makes the part a separate element. The places of the parts - in the 3D plan (tab 1).",

    # Таб 2 - 3D план на етажа (22.11.2026)
    "2. 3D план": "2. 3D plan",
    "🖼️ Чертежът като фон": "🖼️ The drawing as a background",
    "Друг файл за фон (PDF или картина) - само ако не е разчетеният в таб 1:":
        "Another file for the background (PDF or image) - only if it is not the one read in tab 1:",
    "Фонът е чертежът от таб 1: „{name}“.": "The background is the drawing from tab 1: “{name}”.",
    "Файлът на „{name}“ не е зареден (пази се само докато страницата е отворена) - качете го тук или в таб 1.":
        "The file of “{name}” is not loaded (it is kept only while the page is open) - upload it here or in tab 1.",
    "Файлът на „{name}“ не е запазен с проекта - качете го тук (ще се запази) или го разчетете в таб 1.":
        "The file of “{name}” is not saved with the project - upload it here (it will be saved) or read it in tab 1.",

    # Чертежите с проекта в Google Drive (30.11.2026)
    "⚠️ Чертежът „{name}“ е над {mb} MB - не е запазен с проекта (пази се само докато страницата е отворена).":
        "⚠️ The drawing “{name}” is over {mb} MB - it is not saved with the project (it is kept only while the "
        "page is open).",
    "Записване на чертежа в Google Drive...": "Saving the drawing to Google Drive...",
    "☁️ Чертежът „{name}“ е запазен с проекта в Google Drive.":
        "☁️ The drawing “{name}” is saved with the project in Google Drive.",
    "⚠️ Чертежът „{name}“ не можа да се запише в Google Drive: {error}":
        "⚠️ The drawing “{name}” could not be saved to Google Drive: {error}",
    "Зареждане на чертежа от Google Drive...": "Loading the drawing from Google Drive...",
    "⚠️ Чертежът „{name}“ не можа да се зареди от Google Drive: {error}":
        "⚠️ The drawing “{name}” could not be loaded from Google Drive: {error}",
    "Чертеж (PDF или картина):": "Drawing (PDF or image):",
    "Страница:": "Page:",
    "Мащаб на чертежа 1:": "Drawing scale 1:",
    "Мащабът, в който е начертан листът (напр. 1:50). Сканиран лист може да е с друг размер - тогава го "
    "нагласете с − / + в групата „🗺️ Фон“ над плана.":
        "The scale of the sheet (e.g. 1:50). A scanned sheet may have a different size - then adjust it with − / + in "
        "the “🗺️ Background” group above the plan.",
    "Видимост на фона": "Background visibility",
    "🙈 Скрий фона": "🙈 Hide the background",
    "🖼️ Покажи фона": "🖼️ Show the background",
    "Фонът в PDF-а (бледо, под елементите)": "The background in the PDF (faint, under the elements)",
    "Влачете елементите с мишката до мястото им (приблизително е достатъчно). Клик върху елемент го избира: "
    "кръгчето над него го върти под всякакъв ъгъл (през 5°, със Shift - през 1°), „Ъгъл“ - точен ъгъл, "
    "„↺ 90°“ / „↻ 90°“ (или клавиш R) - на 90°, „⇋ Огледално“ (или M) го обръща. Колелцето приближава, влачене на "
    "празно място мести изгледа. Местата, които нагласите, се пазят с проекта.":
        "Drag the elements with the mouse to their place (approximately is enough). A click on an element selects "
        "it: the circle above it rotates it to any angle (in 5° steps, with Shift - 1°), “Angle” - an exact angle, "
        "“↺ 90°” / “↻ 90°” (or the R key) - by 90°, “⇋ Mirror” (or M) flips it. The mouse wheel zooms, dragging an "
        "empty spot moves the view. The positions you set are saved with the project.",
    "⚠️ Местата в 3D плана са твърде много за архива - пазят се само докато страницата е отворена.":
        "⚠️ The positions in the 3D plan are too many for the archive - they are kept only while the page is open.",
    "⚠️ Местата в 3D плана не можаха да се запишат: {error}":
        "⚠️ The positions in the 3D plan could not be saved: {error}",
    "↺ 90°": "↺ 90°",
    "↻ 90°": "↻ 90°",
    "Ъгъл:": "Angle:",
    "⇋ Огледално": "⇋ Mirror",
    "⤢ Целият план": "⤢ Whole plan",
    "Влачете елементите; клик върху елемент го избира.": "Drag the elements; a click on an element selects it.",
    "Избран: {name} - кръгчето го върти.": "Selected: {name} - the circle rotates it.",
    "✅ Таблицата с кофражни елементи е обновена и проектът е записан.": "✅ The formwork elements table is updated and the project is saved.",
    "„➕ Нов елемент“ (вдясно от плана) и „✏️ Размери“ на избрания елемент (или двоен клик върху него) отварят "
    "прозорец с полетата. В лентата: „⧉ Копирай“ (Ctrl+C) и „📋 Постави“ (Ctrl+V - там, където е мишката) - още "
    "един брой, „🗑 Изтрий“ (Delete). Промените отиват направо в таблицата с кофражни елементи и се записват - "
    "незаписаните промени в нея се губят.":
        "“➕ New element” (to the right of the plan) and “✏️ Dimensions” of the selected element (or a double click "
        "on it) open a window with the fields. In the bar: “⧉ Copy” (Ctrl+C) and “📋 Paste” (Ctrl+V - where the mouse "
        "is) - one more piece, “🗑 Delete” (Delete). The changes go straight into the formwork elements table and are "
        "saved - unsaved changes in it are lost.",
    "✏️ Размери на елемента": "✏️ Element dimensions",
    "✏️ Размери": "✏️ Dimensions",
    "🗑 Изтриване": "🗑 Deleting",
    "Името и размерите на избрания елемент (или двоен клик върху него).":
        "The name and the dimensions of the selected element (or a double click on it).",
    "Избран: {name}": "Selected: {name}",
    "Кликнете елемент в плана, за да го изберете.": "Click an element in the plan to select it.",
    "ℹ️ Няма елементи - добавете ги с „➕ Нов елемент“ вдясно от плана или в таблицата с кофражни елементи.":
        "ℹ️ No elements - add them with “➕ New element” to the right of the plan or in the formwork elements table.",
    "➕ Нов елемент": "➕ New element",
    "⧉ Копирай": "⧉ Copy",
    "📋 Постави": "📋 Paste",
    "Копиран: {name} - Ctrl+V го поставя там, където е мишката.":
        "Copied: {name} - Ctrl+V pastes it where the mouse is.",
    "Да се изтрие ли „{name}“? Бройката в таблицата с кофражни елементи намалява с 1 (при 1 бр. редът се маха).":
        "Delete “{name}”? The quantity in the formwork elements table goes down by 1 (at 1 pc. the row is removed).",
    "🗑 Да, изтрий": "🗑 Yes, delete",
    "📍 Постави под чертежа": "📍 Place below the drawing",
    "Попълнете: {missing}.": "Fill in: {missing}.",
    "Важи за всички {n} бр. от реда": "Applies to all {n} pcs. of the row",
    "Без отметка - само този брой: той става нов ред в таблицата.":
        "Unticked - only this piece: it becomes a new row in the table.",
    "💾 Запази промените": "💾 Save the changes",
    "Празно = стандартната височина на проекта": "Empty = the standard height of the project",
    "Празна = като стена A": "Empty = as wall A",
    "↺ Подреди наново": "↺ Arrange again",
    "Връща елементите на местата им по чертежа, другите - един до друг под него (преместеното с мишката се губи).":
        "Puts the elements back in their places on the drawing, the others side by side below it (what was moved "
        "with the mouse is lost).",
    "📍 Постави елементите по чертежа": "📍 Place the elements by the drawing",
    "Местата от разчитането с Gemini (приблизително) и от контурите на бетона във векторен PDF (точно). "
    "Елементите, преместени с мишката, остават, където са.":
        "The places from the Gemini reading (approximate) and from the concrete outlines in a vector PDF (exact). "
        "Elements moved with the mouse stay where they are.",
    "📏 Мащабът е определен по елементите на чертежа: 1:{n}.": "📏 The scale was found from the drawing's elements: 1:{n}.",
    "📏 Мащабът е определен по елементите на чертежа.": "📏 The scale was found from the drawing's elements.",
    "📍 По чертежа: {n} от {total} елемента ({pdf} по контура в PDF-а, {gemini} по Gemini - приблизително). "
    "Другите са под чертежа - влачете ги до мястото им.":
        "📍 By the drawing: {n} of {total} elements ({pdf} by the outline in the PDF, {gemini} by Gemini - "
        "approximate). The others are below the drawing - drag them to their place.",
    "📍 Местата на елементите не са намерени в чертежа (няма места от разчитането и контури в PDF-а до имената им) "
    "- влачете ги с мишката.":
        "📍 The places of the elements were not found in the drawing (no places from the reading and no outlines in "
        "the PDF next to their names) - drag them with the mouse.",
    "Чертане на 3D плана...": "Drawing the 3D plan...",
    # няколко чертежа в 3D плана (11.12.2026)
    "📄 Генерирай 3D PDF на този чертеж": "📄 Generate the 3D PDF of this drawing",
    "📥 Изтегли 3D плана на чертежа (PDF)": "📥 Download the 3D plan of the drawing (PDF)",
    "➕ Добави нов чертеж": "➕ Add a new drawing",
    "Име на чертежа (по желание):": "Drawing name (optional):",
    "по подразбиране - името на файла": "by default - the file name",
    "➕ Създай чертежа": "➕ Create the drawing",
    "Изберете файла на чертежа (PDF или картина).": "Choose the drawing file (PDF or image).",
    "📚 Общ 3D PDF (всички чертежи)": "📚 Combined 3D PDF (all drawings)",
    "По една страница за всеки чертеж - с местата и фона, запазени за него.":
        "One page per drawing - with the places and background saved for it.",
    "📥 Изтегли общия 3D план (PDF)": "📥 Download the combined 3D plan (PDF)",
    "Име на чертежа:": "Drawing name:",
    "▾ Сгъни": "▾ Collapse",
    "▸ Отвори": "▸ Open",
    "🤖 AI разчитане на чертежа": "🤖 AI reading of the drawing",
    "Файлът на чертежа не е зареден - качете го в „🖼️ Чертежът като фон“ отдолу.":
        "The drawing file is not loaded - upload it in “🖼️ Drawing as background” below.",
    "Елементите ще се добавят като нов чертеж „{name}“ най-отдолу.":
        "The elements will be added as a new drawing “{name}” at the bottom.",
    "⏳ Друг чертеж се разчита в момента - изчакайте го.": "⏳ Another drawing is being read right now - wait for it.",
    "За кои чертежи:": "For which drawings:",
    "⚠️ Файлът „{name}“ не може да се отвори - качете го отново тук.":
        "⚠️ The file “{name}” cannot be opened - upload it again here.",
    "📚 Всички чертежи (общ файл)": "📚 All drawings (one file)",
    "Само за този чертеж - без корекциите на бройките и без тактовете (те са за целия проект).":
        "Only for this drawing - without the quantity corrections and the takts (they are for the whole project).",

    # Таб 1
    "1. Избор на начин за въвеждане на елементи": "1. How to enter the elements",
    "Изберете режим на работа:": "Choose the working mode:",
    "🤖 Автоматично разчитане от чертежи": "🤖 Automatic reading from drawings",
    "⌨️ Ръчно въвеждане (Таблица)": "⌨️ Manual entry (Table)",
    "Качване на чертеж и AI разчитане": "Upload a drawing and AI reading",
    "Чертеж „{name}“ вече е разчетен в този проект:": "Drawing “{name}” has already been read in this project:",
    "Замени елементите му": "Replace its elements",
    "Добави като нов чертеж": "Add as a new drawing",
    "Елементите ще се добавят като Чертеж {n} под вече разчетените.":
        "The elements will be added as Drawing {n} below the ones already read.",
    "Чертеж „{name}“: {n} елемента - записани в проекта.": "Drawing “{name}”: {n} elements - saved in the project.",
    "📄 Чертеж {i}: {name}": "📄 Drawing {i}: {name}",
    "⚠️ Забележки на AI - Чертеж {i}: {name}": "⚠️ AI notes - Drawing {i}: {name}",
    "📍 Откъде е всеки елемент - Чертеж {i}: {name} ({n})": "📍 Where each element is from - Drawing {i}: {name} ({n})",
    "Изпратен като PDF (с текста в него).": "Sent as a PDF (with its text).",
    "Изпратен като изображения на страниците.": "Sent as page images.",
    "Качен през File API (голям файл) и изтрит след разчитането.":
        "Uploaded via the File API (large file) and deleted after reading.",
    "Как да се разчете чертежът:": "How to read the drawing:",
    "Автоматично": "Automatic",
    "Като текст (PDF)": "As text (PDF)",
    "Като картина": "As an image",
    "Автоматично: плотиран PDF (с текст вътре) - като PDF, кóтите се четат от текста; сканиран или принтиран PDF "
    "(без текст) - като картини на страниците. Изберете на ръка, ако автоматичният избор не е подходящ (напр. "
    "кóтите са линии, а не текст).":
        "Automatic: a plotted PDF (with text inside) is sent as a PDF and the dimensions are read from the text; a "
        "scanned or printed PDF (no text) is sent as page images. Choose manually if the automatic choice does not "
        "fit (e.g. the dimensions are lines, not text).",
    "🔁 Двойна проверка (разчита чертежа два пъти и сравнява)": "🔁 Double check (reads the drawing twice and compares)",
    "Разликите между двете разчитания излизат в забележките на AI - там проверете таблицата. Отнема двойно време и "
    "изразходва двойно от безплатното ограничение на ключа.":
        "The differences between the two readings appear in the AI notes - check the table there. Takes twice as "
        "long and uses twice as much of the key's free quota.",
    "да": "yes",
    "не": "no",
    "Затворен край 3": "Closed end 3",
    "🔁 Двойна проверка: двете разчитания съвпадат.": "🔁 Double check: both readings match.",
    "🔁 Двойната проверка не мина: {error}": "🔁 The double check failed: {error}",
    "🔁 Двойна проверка: {name} е само в първото разчитане (в таблицата е) - проверете го.":
        "🔁 Double check: {name} is only in the first reading (it is in the table) - check it.",
    "🔁 Двойна проверка: {name} е само във второто разчитане (не е в таблицата) - проверете чертежа.":
        "🔁 Double check: {name} is only in the second reading (not in the table) - check the drawing.",
    "🔁 Двойна проверка: {name} - {field}: {first} (в таблицата) / {second} (второ разчитане).":
        "🔁 Double check: {name} - {field}: {first} (in the table) / {second} (second reading).",
    # gemini_agent2.TRUNCATED_NOTE - бележките на Gemini са на езика на екрана, а тази я добавя програмата
    "Отговорът на Gemini е отрязан - чертежът е твърде голям. Разделете го на части или опитайте с по-малко "
    "страници.":
        "The Gemini answer was cut off - the drawing is too large. Split it into parts or try with fewer pages.",
    # „⏹ Спри разчитането“ (02.12.2026); app.STOPPED_NOTE - и в забележките на AI
    "Разчитането е спряно с „⏹ Спри разчитането“ - в таблицата са само елементите, които Gemini беше написал "
    "дотук; останалите липсват.":
        "The reading was stopped with “⏹ Stop reading” - the table has only the elements Gemini had written so far; "
        "the rest are missing.",
    "⏹ Спри разчитането": "⏹ Stop reading",
    # мащабът на чертежа в 3D плана - ➖ / ➕ / ↺ (02.12.2026)
    "🗺️ Фон:": "🗺️ Background:",
    "Мащабът само на чертежа отдолу: − / + - с 1 % (със Shift - с 0,1 %), само на екрана; „💾 Запази мащаба“ го "
    "записва. Елементите остават в истинските си размери - нагласете чертежа, докато бетонът му съвпадне с тях.":
        "The scale of the drawing underneath only: − / + - by 1 % (with Shift - by 0.1 %), on screen only; “💾 Save "
        "scale” saves it. The elements keep their real size - adjust the drawing until its concrete matches them.",
    "💾 Запази мащаба": "💾 Save scale",
    "Записва мащаба с проекта; елементите остават, където са.":
        "Saves the scale with the project; the elements stay where they are.",
    "Мащабът, определен при зареждането на чертежа": "The scale determined when the drawing was loaded",
    "🗺️ **Мащаб на чертежа:** − / + в оранжевата група „🗺️ Фон“ над плана сменят размера само на чертежа отдолу (със Shift - "
    "по-фино), само на екрана. Нагласете го, докато бетонът на чертежа съвпадне с елементите, и натиснете „💾 Запази "
    "мащаба“ - пази се с проекта, елементите остават, където са.":
        "🗺️ **Drawing scale:** − / + in the orange “🗺️ Background” group above the plan change the size of the drawing underneath only "
        "(with Shift - finer), on screen only. Adjust it until the concrete of the drawing matches the elements and press "
        "“💾 Save scale” - it is saved with the project, the elements stay where they are.",
    "🗺️ Мащабът на чертежа е нагласен на ръка ({scale}) и се пази с проекта; „↺“ в оранжевата група над плана връща "
    "определения при зареждането.":
        "🗺️ The drawing scale is set by hand ({scale}) and saved with the project; “↺” in the orange group above the plan "
        "restores the one determined when the drawing was loaded.",
    "⚠️ Мащабът на чертежа не можа да се запише: {error}": "⚠️ The drawing scale could not be saved: {error}",
    "⏳ Извличане на вертикални кофражни елементи... {time}": "⏳ Extracting vertical formwork elements... {time}",
    "{m} мин {s} с": "{m} min {s} s",
    "{s} с": "{s} s",
    "Написани елементи: {n}": "Elements written: {n}",
    "⛔ Разчитането е спряно. Gemini още не беше написал нито един елемент - нищо не е записано.":
        "⛔ The reading was stopped. Gemini had not written any element yet - nothing was saved.",
    "⛔ Разчитането е спряно. Gemini беше написал {n} елемента от чертежа „{name}“ - останалите липсват.":
        "⛔ The reading was stopped. Gemini had written {n} elements of the drawing “{name}” - the rest are missing.",
    "💾 Запази разчетените {n} елемента": "💾 Save the {n} elements read",
    "🗑 Изхвърли": "🗑 Discard",
    "Разчетеното е изхвърлено - нищо не е записано.": "The reading was discarded - nothing was saved.",
    "📄 Без чертеж (въведени ръчно)": "📄 No drawing (entered manually)",
    "{n} елемента": "{n} elements",
    "Към кой чертеж?": "To which drawing?",
    "Чертеж {i}: {name}": "Drawing {i}: {name}",
    "Без чертеж (въведени ръчно)": "No drawing (entered manually)",
    "➕ Нова таблица…": "➕ New table…",
    "Име на новата таблица": "Name of the new table",
    "напр. Етаж 2 - ръчно": "e.g. Floor 2 - manual",
    "Само при „➕ Нова таблица…“ в „Към кой чертеж?“.": "Only with “➕ New table…” in “To which drawing?”.",
    "Напишете име на новата таблица, което го няма в проекта, и натиснете отново „➕ Добави елемент“.":
        "Type a name for the new table that is not in the project yet and press “➕ Add element” again.",
    "📄 Чертежи в проекта ({n}) - преименуване и изтриване": "📄 Drawings in the project ({n}) - rename and delete",
    "Първо натиснете „💾 Запази и Изчисли“ - незаписаните промени в таблиците се губят.":
        "First press “💾 Save and Calculate” - unsaved changes in the tables are lost.",
    "Чертеж {i} ({n} елемента)": "Drawing {i} ({n} elements)",
    "✏️ Преименувай": "✏️ Rename",
    "Името е празно или вече има такъв чертеж.": "The name is empty or such a drawing already exists.",
    "Отказ": "Cancel",
    "Да се изтрият ли {n} елемента на „{name}“?": "Delete the {n} elements of “{name}”?",
    "🗑 Да, изтрий чертежа": "🗑 Yes, delete the drawing",
    "🗑 Да, изтрий таблицата": "🗑 Yes, delete the table",
    "Без чертеж ({n} елемента)": "No drawing ({n} elements)",
    "🗑 Изтрий": "🗑 Delete",
    "Изберете чертеж (PDF, PNG, JPG):": "Choose a drawing (PDF, PNG, JPG):",
    "🖼️ Преглед на файла": "🖼️ File preview",
    "Качен чертеж": "Uploaded drawing",
    " - стр. 1 от {n}; към AI отиват всички {n}": " - page 1 of {n}; all {n} pages are sent to the AI",
    "Грешка при зареждането: {error}": "Loading error: {error}",
    "AI Разчитане": "AI Reading",
    "Избери AI модел за разчитане:": "Choose the AI model:",
    "Изберете кой модел на Gemini да анализира чертежа.": "Choose which Gemini model analyses the drawing.",
    "⚠️ Моля, въведете Gemini API Key в страничното меню.": "⚠️ Please enter the Gemini API Key in the sidebar.",
    "🔍 Разчети чертежа с Vision AI": "🔍 Read the drawing with Vision AI",
    "Извличане на вертикални кофражни елементи...": "Extracting vertical formwork elements...",
    "✅ Готово! Разчетено с: **{model}**": "✅ Done! Read with: **{model}**",
    "Грешка при анализа: {error}": "Analysis error: {error}",
    "⌨️ Ръчно въвеждане и управление в таблицата": "⌨️ Manual entry and table management",
    "📏 Стандартна височина на етажа": "📏 Standard storey height",
    "Стандартна височина за всички елементи:": "Standard height for all elements:",
    "270 см": "270 cm",
    "300 см": "300 cm",
    "Друга": "Other",
    "Височина (см):": "Height (cm):",
    "Елементите с празна „Височина (см)“ в таблицата се смятат с {h} см. Височината, въведена в таблицата, "
    "остава с предимство.":
        "Elements with an empty “Height (cm)” in the table are calculated with {h} cm. A height entered in the "
        "table takes precedence.",
    "↕️ Приложи {h} см към всички редове": "↕️ Apply {h} cm to all rows",
    "Записва стандартната височина във всички редове на таблицата, включително разчетените от чертежа. "
    "Незапазените промени в таблицата се губят - първо натиснете „Запази и Изчисли“.":
        "Writes the standard height into all table rows, including those read from the drawing. Unsaved "
        "changes in the table are lost - click “Save and Calculate” first.",
    "ℹ️ Таблицата е празна - няма редове за промяна.": "ℹ️ The table is empty - there are no rows to change.",
    "✅ Височина {h} см е записана в {n} реда.": "✅ Height {h} cm was written into {n} rows.",
    "Тип елемент": "Element type",
    "Наименование / Маркировка": "Name / Mark",
    "Брой": "Qty",
    "Стена A (см)": "Wall A (cm)",
    "При права стена и колона - дължината": "For a straight wall and a column - the length",
    "Дебелина стена A (см)": "Wall A thickness (cm)",
    "Стена B (см)": "Wall B (cm)",
    "Дебелина стена B (см)": "Wall B thickness (cm)",
    "L-, П- и Т-стена; празна = като стена A (попълва се само когато е различна)":
        "L-, U- and T-wall; empty = same as wall A (fill in only when different)",
    "Стена C (см)": "Wall C (cm)",
    "При Т-стена: от левия край на полката до лявото лице на реброто; празно = реброто е в средата":
        "For a T-wall: from the left end of the flange to the left face of the stem; empty = the stem is in the middle",
    "Дебелина стена C (см)": "Wall C thickness (cm)",
    "П-стена; при Т-стена - полката вляво от реброто (дължината „Стена C“); празна = като стена A "
    "(попълва се само когато е различна)":
        "U-wall; for a T-wall - the flange left of the stem (the “Wall C” length); empty = same as wall A "
        "(fill in only when different)",
    "Височина (см)": "Height (cm)",
    "Затворен край 1": "Closed end 1",
    "Затворен край 2": "Closed end 2",
    "Затворен край 3 (само T-стена)": "Closed end 3 (T-wall only)",
    "Какъв елемент да се добави?": "Which element should be added?",
    "Изберете тип елемент": "Choose an element type",
    "➕ Добави елемент": "➕ Add element",
    "Записва таблицата и добавя нов ред от избрания тип (1 бр., затворени краища).":
        "Saves the table and adds a new row of the chosen type (1 pc, closed ends).",
    "💾 Запази и Изчисли": "💾 Save and Calculate",
    "Изберете тип елемент и натиснете отново „➕ Добави елемент“.":
        "Choose an element type and click “➕ Add element” again.",
    "✅ Данните са запазени и преизчислени успешно! Можете да проверите резултатите в следващите табове.":
        "✅ The data was saved and recalculated! You can check the results in the next tabs.",
    "👁 Преглед на елементите": "👁 Element preview",
    "Прегледът показва записаните данни - обновява се след „Запази и Изчисли“. Полетата се отварят без "
    "презареждане; отметката „Покажи изгледа отпред“ презарежда страницата, затова първо запишете промените в "
    "таблицата.":
        "The preview shows the saved data - it is updated after “Save and Calculate”. The panels open without "
        "reloading; the “Show front view” checkbox reloads the page, so save the table changes first.",
    "ℹ️ Няма записани елементи за преглед.": "ℹ️ There are no saved elements to preview.",

    # Типове елементи
    "Колона": "Column",
    "Права стена": "Straight wall",
    "L-стена": "L-wall",
    "П-стена": "U-wall",
    "T-стена": "T-wall",
    "Права Стена": "Straight Wall",
    "L-образна Стена": "L-shaped Wall",
    "П-образна Стена": "U-shaped Wall",
    "T-образна Стена": "T-shaped Wall",
    "Шахта": "Shaft",
    "Празна = квадратна шахта (B = A)": "Empty = square shaft (B = A)",
    "• **{name}**: При шахта не се ползват {fields} - дебелината е „Дебелина стена A“ за четирите стени, празна Стена B = квадратна шахта.":
        "• **{name}**: {fields} are not used for a shaft - the thickness is “Wall A thickness” for all four walls, an empty Wall B = square shaft.",

    # Преглед на елемент
    ", затворени краища: {n}": ", closed ends: {n}",
    "бр.": "pcs",
    "панела": "panels",
    "ъгли": "corners",
    "ригели": "walers",
    "верт.": "props",
    "ръкохватки": "handles",
    "шпилки": "tie rods",
    "Елементът не може да се начертае - проверете размерите ({error}).":
        "The element cannot be drawn - check the dimensions ({error}).",
    "Количества ({n} бр.): ": "Quantities ({n} pcs): ",
    "Изглед отгоре": "Top view",
    "Покажи изгледа отпред": "Show the front view",
    "Изглед отпред": "Front view",

    # Редове по височина
    "Ред {i}: Компенсатор TC ({h} cm)": "Row {i}: Compensator TC ({h} cm)",
    "Ред {i}: Полегнал ({h} cm)": "Row {i}: Lying ({h} cm)",
    "Ред {i}: Изправен ({h} cm)": "Row {i}: Upright ({h} cm)",

    # Предупреждения за размерите
    "Стена A": "Wall A",
    "Стена B": "Wall B",
    "Стена C": "Wall C",
    "Дебелина стена A": "Wall A thickness",
    "Височина": "Height",
    "Дължината": "The length",
    "• **{name}**: липсва размер ({missing}) - празен или 0. Попълнете го в таблицата, иначе сметката и чертежът "
    "не са верни.":
        "• **{name}**: missing dimension ({missing}) - empty or 0. Fill it in the table, otherwise the "
        "calculation and the drawing are wrong.",
    "• **{name}**: Височина {h} cm не е кратна на 5 cm (закръгля се нагоре до 5 cm).":
        "• **{name}**: Height {h} cm is not a multiple of 5 cm (rounded up to 5 cm).",
    "• **{name}**: {label} {value} cm не е кратна на 5 cm - панели до {panels} cm + дървена дъска {board} cm "
    "(само на чертежа, не влиза в сметката и площта).":
        "• **{name}**: {label} {value} cm is not a multiple of 5 cm - panels up to {panels} cm + timber board "
        "{board} cm (drawing only, not in the quantities or the area).",
    "• **{name}**: Мястото на реброто (Стена C = {l3} cm) не е кратно на 5 cm.":
        "• **{name}**: The stem position (Wall C = {l3} cm) is not a multiple of 5 cm.",
    "• **{name}**: Реброто на {l3} cm от левия край не оставя място за ъгъл IN (10 cm) и поне 5 cm панел от двете "
    "страни на полката ({l1} cm) - проверете Стена C.":
        "• **{name}**: A stem at {l3} cm from the left end leaves no room for an IN corner (10 cm) and at least a "
        "5 cm panel on both sides of the flange ({l1} cm) - check Wall C.",
    "• **{name}**: Страна A ({l1} cm) или B ({l2} cm) е твърде къса за T-стена с дебелина {t} cm - проверете "
    "Стена A и Стена B.":
        "• **{name}**: Side A ({l1} cm) or B ({l2} cm) is too short for a T-wall {t} cm thick - check Wall A and "
        "Wall B.",
    "• **{name}**: {small} - размерите са в **сантиметри**; въведени ли са в метри? (напр. 2.5 м = 250 см)":
        "• **{name}**: {small} - dimensions are in **centimetres**; were they entered in metres? "
        "(e.g. 2.5 m = 250 cm)",
    "Дебелина стена B": "Wall B thickness",
    "Дебелина стена C": "Wall C thickness",
    "• **{name}**: {label} {value} cm е необичайна (обикновено 10-100 cm) - проверете размера.":
        "• **{name}**: {label} {value} cm is unusual (normally 10-100 cm) - check the dimension.",
    "• **{name}**: Височина {h} cm е необичайна (обикновено 20-1200 cm) - проверете размера.":
        "• **{name}**: Height {h} cm is unusual (normally 20-1200 cm) - check the dimension.",
    "• **{name}**: Дължината ({l} cm) е по-малка от дебелината ({t} cm) - разменени ли са?":
        "• **{name}**: The length ({l} cm) is less than the thickness ({t} cm) - are they swapped?",
    "• **{name}**: {label} ({l} cm) е твърде къса - до ъглите са нужни {k} cm и поне 5 cm панел. Проверете "
    "размерите.":
        "• **{name}**: {label} ({l} cm) is too short - the corners need {k} cm plus at least a 5 cm panel. "
        "Check the dimensions.",

    # Склад - предупреждения
    "⚠️ Не стигат в склада (таб „Складова наличност“):": "⚠️ Not enough in stock (tab “Stock”):",
    "- **{k}**: нужни {q} бр., на склад {a} бр. (не стигат {d} бр.)":
        "- **{k}**: needed {q} pcs, in stock {a} pcs (short by {d} pcs)",
    "⚠️ Няма ги в складовата наличност:": "⚠️ Not in the stock list:",
    "- **{k}**: нужни {q} бр.": "- **{k}**: needed {q} pcs",

    # Редене според складовата наличност
    "📦 Редене според складовата наличност": "📦 Layout by available stock",
    "Панелите се редят по алгоритъма. Когато някой панел не стига в склада (таб „Складова "
    "наличност“), той се заменя с най-малко по-малки налични панели в същия ред; ако няма по-малки - "
    "сегментът се реди наново от наличните (и по-големи) панели; ако и така не стига - елементът се "
    "пренарежда по височина (напр. 300 = 120 + 120 + 60). Когато не може изцяло - частично, с най-малък "
    "недостиг. Най-големите елементи вземат от склада първи. Аксесоарите не се заменят. "
    "Отметката се пази в проекта.":
        "Panels are laid out by the algorithm. When a panel is short in stock (tab “Stock”), it is replaced "
        "with the fewest smaller panels in stock in the same row; if there are none, the segment is re-laid "
        "from the panels in stock (larger ones too); if that is not enough, the element is re-laid by height "
        "(e.g. 300 = 120 + 120 + 60). When it cannot be done fully - partially, with the smallest shortage. "
        "The largest elements take from stock first. Accessories are not replaced. "
        "The checkbox is saved with the project.",
    "ℹ️ Редене според складовата наличност: няма въведена наличност - панелите са по алгоритъма.":
        "ℹ️ Layout by available stock: no stock quantities entered - panels follow the algorithm.",
    "- **{e}**: пренареден по височина - {levels} см": "- **{e}**: re-laid by height - {levels} cm",
    "- **{e}**: {old} → {new} ({n} места)": "- **{e}**: {old} → {new} ({n} places)",
    "🔁 Редене според складовата наличност - сменени панели:": "🔁 Layout by available stock - replaced panels:",
    "✅ Редене според складовата наличност: всички панели по алгоритъма са налични.":
        "✅ Layout by available stock: all panels of the algorithm layout are in stock.",
    "{k} - не стигат {n} бр.": "{k} - {n} pcs short",
    "- **{e}**: {missing}": "- **{e}**: {missing}",
    "⚠️ Редене според складовата наличност - не може да се нареди изцяло от склада (няма с какво "
    "да се заменят):":
        "⚠️ Layout by available stock - cannot be laid out fully from stock (nothing to replace them with):",
    "Аксесоарите (ригели, ъгли, ръкохватки, шпилки ...) не се заменят - следват панелите.":
        "Accessories (walings, corners, handles, tie rods ...) are not replaced - they follow the panels.",
    "ℹ️ Редене според складовата наличност: по таблицата панелите стигат - недостигът по-долу е от "
    "обединените елементи или корекциите в таб 3.":
        "ℹ️ Layout by available stock: by the table the panels are enough - the shortage below comes from "
        "joined elements or the corrections in tab 3.",

    # Таб 3
    "3. Спецификация на кофражните елементи и панели TEKO": "3. Specification of formwork elements and TEKO panels",
    "ℹ️ Въведете елементи в Таб 1 и натиснете 'Запази и Изчисли'.":
        "ℹ️ Enter elements in Tab 1 and click 'Save and Calculate'.",
    "Елемент": "Element",
    "Размери": "Dimensions",
    "Площ (m²)": "Area (m²)",
    "Разпределение по височина": "Height breakdown",
    "Панели TEKO (Вид и брой)": "TEKO panels (type and qty)",
    "Код на панела / коф. елемент": "Panel / formwork element code",
    "Общ брой (бр.)": "Total qty (pcs)",
    "Изчислено (бр.)": "Calculated (pcs)",
    "- **{item}**: изчислено {c} бр. → {q} бр.": "- **{item}**: calculated {c} pcs → {q} pcs",
    " ⚠️ изчисленото се е сменило след корекцията (беше {old} бр.) - проверете":
        " ⚠️ the calculated quantity changed after the correction (was {old} pcs) - please check",
    "✏️ Коригирани бройки (влизат в теглото, Excel „Кол. сметка“, PDF и склада):":
        "✏️ Corrected quantities (used in the weight, Excel “Bill of quantities”, PDF and stock):",
    "✏️ Бройките могат да се коригират (напр. по-малко вертикализатори - клиентът вече ги има): "
    "сменете „Общ брой“, изтрийте ред (кошчето) или добавете артикул („+“ под таблицата). "
    "Реденето и сметките на елементите не се сменят.":
        "✏️ Quantities can be corrected (e.g. fewer props - the client already has them): change “Total qty”, "
        "delete a row (the bin) or add an item (“+” below the table). The panel layout and the element "
        "quantities are not changed.",
    "💾 Запази корекциите": "💾 Save corrections",
    "↺ Върни изчислените бройки": "↺ Restore calculated quantities",
    "Маха всички корекции - бройките стават пак изчислените.":
        "Removes all corrections - the quantities return to the calculated ones.",
    "Ед. тегло (kg)": "Unit weight (kg)",
    "Общо тегло (kg)": "Total weight (kg)",
    "Аксесоар / Окомплектовка": "Accessory / Fittings",
    "📊 ОБЩА КОФРАЖНА ПЛОЩ": "📊 TOTAL FORMWORK AREA",
    "⚖️ ОБЩО ТЕГЛО НА КОФРАЖА": "⚖️ TOTAL FORMWORK WEIGHT",
    "⚠️ Предупреждения за нестандартни размери в кофражните елементи":
        "⚠️ Warnings for non-standard dimensions of the formwork elements",
    "📋 Спецификация на кофражните елементи и съответните панели": "📋 Formwork elements and their panels",
    "📦 Панели TEKO (Общо: {w} kg)": "📦 TEKO panels (Total: {w} kg)",
    "Аксесоари и Ъгли (Общо: {w} kg)": "Accessories and Corners (Total: {w} kg)",
    "📊 КСС и чертежи в Excel": "📊 Bill of quantities and drawings in Excel",
    "Лист „Кол. сметка“ - артикулите в реда на офертата; лист за всеки елемент - изглед отгоре и изглед отпред от "
    "клетки (1 клетка = 5 см) за редакция; лист с всички панели за копиране.":
        "Sheet “Bill of quantities” - the items in offer order; a sheet for each element - top and front view made of "
        "cells (1 cell = 5 cm) for editing; a sheet with all panels for copying. The file is in the document language "
        "chosen below.",
    "📊 Създай Excel (КСС и чертежи)": "📊 Create Excel (BoQ and drawings)",
    "Генериране на Excel...": "Generating Excel...",
    "📊 Разпределение на елементите по тактове": "📊 Distribution of elements by cycles",
    "Excel: за всеки такт - елементите му с броя и площта, общо за такта и за всички.":
        "Excel: for each cycle - its elements with quantity and area, totals per cycle and overall.",
    "📊 Създай Excel - разпределение по тактове": "📊 Create Excel - distribution by cycles",
    "📥 Изтегли разпределението по тактове (Excel)": "📥 Download the distribution by cycles (Excel)",
    "📥 Изтегли КСС и чертежи (Excel .xlsx)": "📥 Download BoQ and drawings (Excel .xlsx)",

    "Език на документа:": "Document language:",
    "Езикът, на който се генерира файлът (екранът не се сменя).":
        "The language the file is generated in (the screen does not change).",

    # Таб 4
    "4. Генериране на PDF чертежи и спецификации": "4. PDF drawings and specifications",
    "ℹ️ Въведете елементи в Таб 1, за да генерирате чертежи.": "ℹ️ Enter elements in Tab 1 to generate drawings.",
    # различен от „Име на обект:“ в таб 5 - еднакъв надпис и стойност дават грешка в Streamlit
    "Наименование на обекта:": "Project / site name:",
    "Име на клиент / инвеститор:": "Client / investor name:",
    "📄 Генерирай PDF Чертежи на обект": "📄 Generate the site PDF drawings",
    "Генериране на векторни чертежи и PDF документ...": "Generating vector drawings and the PDF document...",
    "✅ PDF чертежите бяха генерирани успешно!": "✅ The PDF drawings were generated successfully!",
    "📥 Изтегли пълен PDF с чертежи и спецификации": "📥 Download the full PDF with drawings and specifications",

    # Таб 5
    "5. Търговска оферта": "5. Commercial offer",
    "ℹ️ Въведете елементи в Таб 1, за да генерирате оферта.": "ℹ️ Enter elements in Tab 1 to generate an offer.",
    "Клиент / Инвеститор:": "Client / Investor:",
    "Име на обект:": "Site name:",
    "Дата на офертата:": "Offer date:",
    "Тип на офертата:": "Offer type:",
    "Наем на кофраж (€/m² за месец)": "Formwork rental (€/m² per month)",
    "Покупка на нов кофраж (€/m²)": "Purchase of new formwork (€/m²)",
    "Цена на m² (€):": "Price per m² (€):",
    "📄 Създай Word оферта": "📄 Create Word offer",
    "✅ Търговската оферта беше генерирана успешно в Word формат!":
        "✅ The commercial offer was generated in Word format!",
    "📥 Изтегли оферта (Word .docx)": "📥 Download offer (Word .docx)",

    # Таб 6
    "6. Складова наличност": "6. Stock",
    "Архивът в Google не е достъпен ({error}). Наличността се пази само докато страницата е отворена.":
        "The Google archive is not available ({error}). The stock is kept only while the page is open.",
    "Имената, мярката и наличността се редактират в таблицата; ред се добавя с „+“ под таблицата, изтрива се с "
    "отметка вляво и кошчето. „💾 Запази наличността“ записва в Google (общо за всички проекти) и обновява "
    "предупрежденията в табовете; предишната наличност остава в лист „Наличност - история“. Промяна от друг "
    "компютър - с „🔄 Обнови от архива“.":
        "Names, units and quantities are edited in the table; add a row with “+” below the table, delete it with "
        "the checkbox on the left and the bin. “💾 Save stock” saves to Google (shared by all projects) and "
        "updates the warnings in the tabs; the previous stock is kept in the sheet “Наличност - история”. A change "
        "from another computer - with “🔄 Reload from archive”.",
    "Последна промяна на наличността: **{date}**": "Stock last modified: **{date}**",
    "Наличността още не е записана в архива.": "The stock has not been saved to the archive yet.",
    "🔄 Обнови от архива": "🔄 Reload from archive",
    "Зарежда наличността наново от Google (промените от други компютри) - без F5. Незаписаните промени в "
    "таблицата се губят.":
        "Loads the stock again from Google (changes from other computers) - without F5. Unsaved changes in the "
        "table are lost.",
    "Имената, мярката и наличността се редактират в таблицата; ред се добавя с „+“ под таблицата, изтрива се с "
    "отметка вляво и кошчето. „💾 Запази наличността“ обновява предупрежденията в табовете. Без архив (няма ключ "
    "за Google в secrets) наличността се губи при презареждане.":
        "Names, units and quantities are edited in the table; add a row with “+” below the table, delete it with "
        "the checkbox on the left and the bin. “💾 Save stock” updates the warnings in the tabs. Without an "
        "archive (no Google key in secrets) the stock is lost when the page is reloaded.",
    "Мярка": "Unit",
    "Остава": "In stock",
    "💾 Запази наличността": "💾 Save stock",
    "📤 Изтегли като Excel": "📤 Download as Excel",
    "Записаната наличност (без незаписаните промени в таблицата) и нужното за проекта, подредени като "
    "„1. Оферта – софтуер.xlsx“.":
        "The saved stock (without unsaved changes in the table) and the project needs, laid out like "
        "“1. Оферта – софтуер.xlsx”.",
    "Наличност в склада": "Stock in warehouse",
    "Нужно за проекта": "Needed for the project",
    "Остават": "Remaining",
    "Файлът не може да се прочете: {error}": "The file cannot be read: {error}",
    # обединени елементи (27.11.2026)
    "🔗 Обединен елемент": "🔗 Combined element",
    "Частите на един обединен елемент (от таб 2 - „🔗 Обедини“) - в сметките, PDF, Excel и офертата излизат като "
    "един елемент. Изтрито име - частта става отделен елемент.":
        "The parts of one combined element (from tab 2 - “🔗 Combine”) - shown as one element in the bill of "
        "quantities, PDF, Excel and the offer. Delete the name to make the part a separate element again.",
    "край 1": "end 1",
    "край 2": "end 2",
    "край 3": "end 3",
    "**Части ({n}):** {names}": "**Parts ({n}):** {names}",
    "Име на обединения елемент": "Name of the combined element",
    "В сметките, PDF, Excel и офертата излиза като „{name}“ (името може да се смени цялото, напр. „Асансьорна "
    "шахта“). Допрените части се доближават до бетона, страните по една линия се редят като една, край в страната на "
    "друга част - 2 x IN.":
        "Shown as “{name}” in the bill of quantities, PDF, Excel and the offer (the whole name can be changed, e.g. "
        "“Elevator shaft”). Touching parts are "
        "moved together up to the concrete, faces on one line are laid out as one, an end against the side of another "
        "part gets 2 x IN.",
    "⚠️ {name}: общото редене не стана ({err}) - частите са редени поотделно.":
        "⚠️ {name}: the joint layout failed ({err}) - the parts are laid out separately.",
    "**Краища, които опират в друга част** - отварят се (без чело и 2 x EX):":
        "**Ends that touch another part** - they are opened (no end panel and no 2 x EX):",
    "{part}: {end} опира в {other}": "{part}: {end} touches {other}",
    "{label} - вече е отворен.": "{label} - already open.",
    "Няма краища, които опират в друга част - затворените краища остават затворени.":
        "No ends touch another part - closed ends stay closed.",
    "🔗 Обедини": "🔗 Combine",
    "Напишете име, което го няма в проекта.": "Enter a name that is not used in the project yet.",
    "🔗 Обединяване на елементи": "🔗 Combine elements",
    "Ctrl + клик (или Shift + клик) върху елементите в плана, после „🔗 Обедини“ - един обединен елемент с ново име в "
    "сметките, PDF, Excel и офертата.":
        "Ctrl + click (or Shift + click) the elements in the plan, then “🔗 Combine” - one combined element with a new "
        "name in the bill of quantities, PDF, Excel and the offer.",
    "✂️ Раздели": "✂️ Split",
    "Частите на „{name}“ стават отделни елементи (отворените краища остават отворени - сложете отметките в таблицата с кофражни елементи, "
    "ако трябва).":
        "The parts of “{name}” become separate elements (open ends stay open - tick them in the formwork elements table if needed).",
    "🔗 Част от „{name}“.": "🔗 Part of “{name}”.",
    "Ctrl + клик - избор на няколко елемента за „🔗 Обедини“.": "Ctrl + click - select several elements to “🔗 Combine”.",
    "Избрани {n} - „🔗 Обедини“ вдясно ги обединява (Ctrl + клик - добави / махни).":
        "{n} selected - “🔗 Combine” on the right combines them (Ctrl + click - add / remove).",
    "🔗 Обединен елемент {name}": "🔗 Combined element {name}",
    # „Качен чертеж“, името на обединения елемент, страните му (потребителят, 30.11.2026)
    "☁️ в Google Drive с проекта": "☁️ in Google Drive with the project",
    "⚠️ само докато страницата е отворена (не е запазен с проекта)":
        "⚠️ only while the page is open (not saved with the project)",
    "Чертеж {i}": "Drawing {i}",
    "качен {date}": "uploaded {date}",
    "Обединен елемент": "Combined element",
    "✏️ Име": "✏️ Name",
    "✏️ Име на обединения елемент": "✏️ Name of the combined element",
    "Ново име на обединения елемент - цялото, напр. „Асансьорна шахта“.":
        "A new name for the combined element - the whole name, e.g. “Elevator shaft”.",
    "Цялото име се сменя - напр. „Асансьорна шахта“ вместо „Обединен елемент Е1“. Излиза така в сметките, PDF, Excel "
    "и офертата.":
        "The whole name is changed - e.g. “Elevator shaft” instead of “Combined element E1”. It is shown like this in "
        "the bill of quantities, PDF, Excel and the offer.",
    "Цялото име се сменя - напр. „Асансьорна шахта“ вместо „Обединен елемент Е1“. Важи след „💾 Запази и Изчисли“.":
        "The whole name is changed - e.g. “Elevator shaft” instead of “Combined element E1”. Applies after "
        "“💾 Save and Calculate”.",
    "💾 Запази": "💾 Save",
    "Името „{name}“ вече е заето - обединеният елемент остава „{old}“.":
        "The name “{name}” is already used - the combined element stays “{old}”.",
    "Страни (както в PDF-а и прегледа)": "Sides (as in the PDF and the preview)",
    "Страна": "Side",
    "страна": "side",
    "Дължина на кофража (см)": "Formwork length (cm)",
    "Част": "Part",
    "(обща страна)": "(shared side)",
    "Сменя се с": "Changed with",
    "ляво": "left",
    "дясно": "right",
    "среда": "middle",
    "Страните не могат да се покажат - проверете размерите ({error}).":
        "The sides cannot be shown - check the dimensions ({error}).",
    "Дължините се сменят в таблицата на частите отгоре. Обща страна (две части по една линия) - от дължините на "
    "двете части.":
        "The lengths are changed in the parts table above. A shared side (two parts on one line) - from the lengths of "
        "both parts.",
    # Корекции и въпроси с AI (30.11.2026)
    "💬 Корекции и въпроси с AI (Gemini)": "💬 Corrections and questions with AI (Gemini)",
    "Напишете или кажете, напр. „К16 да е 40 x 40“, „всички стени на чертеж 2 - височина 300“, „изтрий L3“, „колко "
    "колони има?“. Промените влизат в таблицата само след „✅ Приеми“; разговорът се пази, докато страницата е "
    "отворена, приетите промени - с проекта.":
        "Type or say, e.g. \"K16 should be 40 x 40\", \"all walls on drawing 2 - height 300\", \"delete L3\", \"how "
        "many columns are there?\". The changes go into the table only after \"✅ Accept\"; the conversation is kept "
        "while the page is open, the accepted changes - with the project.",
    "Няма Gemini API ключ - въведете го в страничното меню.": "No Gemini API key - enter it in the sidebar.",
    "Команда или въпрос": "Command or question",
    "напр. К16 да е 40 x 40": "e.g. K16 should be 40 x 40",
    "➤ Изпрати": "➤ Send",
    "🎤 Кажете": "🎤 Speak",
    "Gemini мисли...": "Gemini is thinking...",
    "⚠️ Грешка: {error}": "⚠️ Error: {error}",
    "(не се разбра)": "(not understood)",
    "Действие, което не може да се приложи: {error}": "An action that cannot be applied: {error}",
    "Какво": "What",
    "Беше": "Was",
    "Става": "Becomes",
    "Наименование": "Name",
    "Добавен": "Added",
    "Изтрит": "Deleted",
    "✅ Приеми": "✅ Accept",
    "✖ Откажи": "✖ Reject",
    "✅ Прието - записано в таблицата и в проекта.": "✅ Accepted - saved in the table and in the project.",
    "✖ Отказано - таблицата не е променена.": "✖ Rejected - the table is not changed.",
    "Таблицата е сменена след този отговор - напишете командата отново.":
        "The table has changed after this answer - write the command again.",
    "↩ Върни последната приета промяна": "↩ Undo the last accepted change",
    "↩ Последната приета промяна е върната.": "↩ The last accepted change has been undone.",
    # Тактово редене (01.12.2026)
    "🔁 Тактово редене": "🔁 Takt layout",
    "7. Тактово редене": "7. Takt layout",
    "Елементите се разпределят в тактове, приблизително еднакви по кофражна площ (в допуска). Панелите и "
    "аксесоарите се прехвърлят изцяло между тактовете, затова от всеки артикул е нужно най-голямото количество в "
    "един такт. Програмата търси разпределението с най-малко артикули; всеки брой е отделен елемент, обединеният "
    "елемент - един.":
        "The elements are split into takts of about the same formwork area (within the tolerance). Panels and "
        "accessories move fully between the takts, so of each item the largest quantity in one takt is needed. The "
        "program looks for the split with the fewest items; each piece is a separate element, a combined element - "
        "one.",
    "Брой тактове": "Number of takts",
    "Допуск по площ (%)": "Area tolerance (%)",
    "Колко може всеки такт да се различава от средната площ. По-голям допуск - по-малко артикули.":
        "How much each takt may differ from the average area. Larger tolerance - fewer items.",
    "Офертата и КСС по тактовете": "Offer and bill of quantities by takts",
    "„Кол. сметка“ в Excel, общата сметка в PDF, Word офертата и нужното от склада - с бройките при тактовете, а "
    "не за всичко наведнъж.":
        "\"Bill of quantities\" in Excel, the total in the PDF, the Word offer and the stock need - with the quantities "
        "for the takts, not for everything at once.",
    "Разпределяне по тактове...": "Splitting into takts...",
    "Артикули при {n} такта": "Items with {n} takts",
    "Всичко наведнъж": "Everything at once",
    "Спестени": "Saved",
    "📄 Офертата, „Кол. сметка“ в Excel, общата сметка в PDF и нужното от склада са по тактовете.":
        "📄 The offer, \"Bill of quantities\" in Excel, the total in the PDF and the stock need are by takts.",
    "⚠️ Някои тактове са извън допуска по площ - елементите не могат да се разделят по-равно (напр. един голям "
    "елемент) или има закрепени. Увеличете допуска или махнете закрепванията.":
        "⚠️ Some takts are outside the area tolerance - the elements cannot be split more evenly (e.g. one large "
        "element) or some are pinned. Increase the tolerance or remove the pins.",
    "📋 Тактове": "📋 Takts",
    "Такт": "Takt",
    "Такт {n}": "Takt {n}",
    "Елементи": "Elements",
    "Брой елементи": "Number of elements",
    "Разлика от средното": "Difference from average",
    "Артикули (бр.)": "Items (pcs)",
    "📦 Артикули по тактовете": "📦 Items by takts",
    "Артикул": "Item",
    "Нужно при тактовете": "Needed with takts",
    "✋ Разпределение на елементите": "✋ Split of the elements",
    "Сменете такта на елемент - той се закрепва там (📌), другите се разпределят наново. „↺ Разпредели наново“ "
    "маха всички закрепвания.":
        "Change the takt of an element - it gets pinned there (📌), the others are split again. \"↺ Split again\" "
        "removes all pins.",
    "Закрепен в този такт": "Pinned in this takt",
    "💾 Запази разпределението": "💾 Save the split",
    "💾 Запази настройките": "💾 Save the settings",
    "↺ Разпредели наново": "↺ Split again",
    "Закрепени единици": "Pinned units",
    "Напишете или кажете, напр. „К5 и К7 в такт 2“, „3 такта“, „допуск 15 %“, „разпредели наново“, „колко "
    "вертикализатора спестяваме?“. Промените влизат само след „✅ Приеми“; разговорът се пази, докато страницата е "
    "отворена, приетите промени - с проекта.":
        "Type or say, e.g. \"K5 and K7 in takt 2\", \"3 takts\", \"tolerance 15 %\", \"split again\", \"how many "
        "props do we save?\". The changes apply only after \"✅ Accept\"; the conversation is kept while the page is "
        "open, the accepted changes - with the project.",
    "напр. К5 в такт 2": "e.g. K5 in takt 2",
    "„{op}“ - само в раздела „Тактово редене“": "\"{op}\" - only in the \"Takt layout\" section",
    # Без малки панели (14.12.2026)
    "🪵 Без малки панели": "🪵 No small panels",
    "8. Без малки панели": "8. No small panels",
    "Вариант на реденето с дървени дъски (правят се на обекта) на свободните краища на стените и на колоните от "
    "по-тесните страни, вместо малките панели, които в склада бързо свършват. Панелите на двете лица продължават "
    "отвъд бетона, шпилките минават зад дъските. Таблицата, сметките, офертата и складът в другите табове не се "
    "сменят - файловете на варианта са тук.":
        "A layout variant with boards (beam and board - made on site) at the free ends of the walls and at the "
        "narrower sides of the columns, instead of the small panels that quickly run out in stock. The panels of both "
        "faces continue past the concrete, the tie rods pass behind the boards. The table, quantities, offer and "
        "stock in the other tabs do not change - the files of the variant are here.",
    "ℹ️ Редовете легнали (по височина) не се променят. Дъските само се рисуват - не влизат в сметката и офертата; "
    "площта е по панелите. Корекциите на бройките и тактовете не важат тук.":
        "ℹ️ The horizontal rows (by height) do not change. The boards is only drawn - it is not in the quantities and "
        "the offer; the area is by the panels. The quantity corrections and the takts do not apply here.",
    "Изчисляване на варианта с дъски...": "Calculating the boards variant...",
    "**Панели, които да се избягват** (дъските се слагат само ако ги махат):":
        "**Panels to avoid** (boards is used only if it removes them):",
    "Дъски на край - до (см)": "Boards per end - up to (cm)",
    "Допустим товар на шпилка TR 12 (kN)": "Allowed load of a TR 12 tie rod (kN)",
    "Оценка - не данни на TEKO. Само за проверка на натиска - шпилките зад дъските са през 30 см.":
        "An estimate - not TEKO data. Only to check the pressure - the tie rods behind the boards are every 30 cm.",
    "🔩 Шпилките зад дъските - в офертата, КСС и PDF": "🔩 Tie rods behind the boards - in the offer, BoQ and PDF",
    "Без отметка шпилките и гайките зад дъските не влизат във файловете (на екрана остават, отделен ред).":
        "Unticked, the tie rods and nuts behind the boards are not in the files (on screen they stay, a separate "
        "line).",
    "**Елементи** - махнете отметката, за да остане елементът по алгоритъма:":
        "**Elements** - untick to keep the element by the algorithm:",
    "избягвани панели {a} → {b} бр.; дъски {w}": "avoided panels {a} → {b} pcs; timber {w}",
    "обединен елемент - не се променя": "combined element - not changed",
    "няма свободни краища": "no free ends",
    "не са избрани панели за избягване": "no panels selected to avoid",
    "без избягвани панели": "no avoided panels",
    "няма затворен край": "no closed end",
    "дъските не махат избягваните панели": "the timber does not remove the avoided panels",
    "С дъски": "With timber",
    "Вариант с дъски (за 1 бр.)": "Timber variant (for 1 pc)",
    "💾 Запази и изчисли": "💾 Save and calculate",
    "Елементи с дъски": "Elements with timber",
    "Избягвани панели": "Avoided panels",
    "Кофражна площ": "Formwork area",
    "Остават избягвани панели там, където няма свободен край (до ъгъл, срещу реброто на Т-стена) или в редовете "
    "легнали.":
        "Avoided panels remain where there is no free end (next to a corner, opposite the stem of a T-wall) or in "
        "the horizontal rows.",
    "📦 Сравнение: по алгоритъма и с дъски": "📦 Comparison: by the algorithm and with timber",
    "По алгоритъма": "By the algorithm",
    "Разлика": "Difference",
    "Остават (с дъски)": "Remaining (with timber)",

    # Ръчна корекция на панелите (раздел 2, 22.12.2026)
    "🔧 Ръчна корекция на панелите": "🔧 Manual panel correction",
    "Изберете елемент, панела в него и с какво да се замени - програмата предлага само готови решения със същата "
    "ширина от панелите, които ги има. Срещу всяко място на отсрещната страна (A1) се сменя огледално. Замяната е "
    "върху реденето по склада (когато е с отметка) или по алгоритъма и важи за целия проект - сметките, чертежите, "
    "офертата, склада и тактовете; аксесоарите следват. Обединените елементи и таб „Без малки панели“ - без замени. "
    "Сменени размери на елемента - замените му се махат.":
        "Choose an element, a panel in it and what to replace it with - the program offers only ready-made solutions "
        "of the same width from the panels that exist. Each place on the opposite side (A1) is changed as a mirror. "
        "The replacement is applied on top of the stock-based layout (when ticked) or the algorithm and is valid for "
        "the whole project - the calculations, drawings, quotation, stock and cycles; the accessories follow. "
        "Combined elements and the \"No small panels\" tab - without replacements. Changed element dimensions - its "
        "replacements are removed.",
    "ℹ️ Няма елементи за ръчна корекция (обединените елементи - без).":
        "ℹ️ No elements for manual correction (combined elements are excluded).",
    "Елемент:": "Element:",
    "⚠️ {n} от корекциите на този елемент не се прилагат - реденето отдолу е сменено (по склада или по височина). "
    "Проверете и запазете наново.":
        "⚠️ {n} of the corrections of this element are not applied - the layout below has changed (by stock or by "
        "height). Check and save again.",
    "По склада": "By stock",
    "Ред (см)": "Row (cm)",
    "Сегмент (см)": "Segment (cm)",
    "Ръчно": "Manual",
    "Ширините на панелите отляво надясно, както в изгледа отпред, разделени с „|“.":
        "The panel widths from left to right, as in the front view, separated by \"|\".",
    "↔️ Огледално - същите панели на отсрещната страна (A → A1)":
        "↔️ Mirrored - the same panels on the opposite side (A → A1)",
    "Шпилките минават през фугите между панелите - затова отсрещните страни са огледални. Сменено ръчно и на "
    "отсрещната страна - остава както е написано.":
        "The tie rods pass through the joints between the panels - that is why the opposite sides are mirrored. "
        "Changed by hand on the opposite side as well - stays as written.",
    "💾 Обнови и запази": "💾 Update and save",
    "по склада": "by stock",
    "по алгоритъма": "by the algorithm",
    "ред": "row",
    "напишете ширините на панелите, напр. „60 | 60 | 30 | 30“": "write the panel widths, e.g. \"60 | 60 | 30 | 30\"",
    "няма панел с ширина {w} см за този ред (има: {allowed})":
        "there is no panel {w} cm wide for this row (available: {allowed})",
    "сборът е {s} см, а трябва да е {total} см": "the total is {s} cm, it must be {total} cm",
    "най-много един компенсатор TC в сегмента": "at most one TC compensator in the segment",
    "❌ Корекцията не е запазена - поправете:": "❌ The correction is not saved - fix:",
    "✅ Ръчната корекция е запазена - важи за целия проект.":
        "✅ The manual correction is saved - it is valid for the whole project.",
    "❌ Ръчните корекции са твърде много, за да се запазят в архива (над 49 000 знака). Махнете корекцията на някой "
    "елемент.":
        "❌ There are too many manual corrections to save them in the archive (over 49,000 characters). Remove the "
        "correction of some element.",
    "⚠️ Ръчната корекция на панелите на {n} елемента е махната - размерите им са сменени или са изтрити.":
        "⚠️ The manual panel correction of {n} element(s) is removed - their dimensions were changed or they were "
        "deleted.",
    "**Разлика за 1 бр.** (панели и аксесоари):": "**Difference for 1 pc** (panels and accessories):",
    "Бройките са същите - сменено е само мястото на панелите.":
        "The quantities are the same - only the position of the panels has changed.",
    "С ръчната корекция": "With the manual correction",
    "махнат - сегментът е нареден наново": "removed - the segment is laid out again",
    "всички места": "all places",
    "до {n} места": "up to {n} places",
    "във всеки елемент на проекта": "in every element of the project",
    "↺ Без ширините по сегменти": "↺ Without the segment widths",
    "✅ Ширините по сегменти са махнати.": "✅ The segment widths are removed.",
    "**Панели в елемента (за 1 бр.):** ": "**Panels in the element (for 1 pc):** ",
    "ℹ️ В елемента няма панели за замяна.": "ℹ️ The element has no panels to replace.",
    "{code} - ред {h} см ({n} места)": "{code} - row {h} cm ({n} places)",
    "Замени панел:": "Replace panel:",
    "Махни този панел - сегментът се реди наново от другите панели":
        "Remove this panel - the segment is laid out again from the other panels",
    "(на склад: {q})": "(in stock: {q})",
    "С:": "With:",
    "За:": "For:",
    "този елемент": "this element",
    "всички елементи в проекта с този панел": "all elements in the project with this panel",
    "на всички места": "in all places",
    "Колко места": "How many places",
    "Колко места във всеки елемент": "How many places in each element",
    "💾 Замени и запази": "💾 Replace and save",
    "✅ Замяната е запазена - важи за целия проект: {what}":
        "✅ The replacement is saved - it is valid for the whole project: {what}",
    "**Направени замени** (за този елемент):": "**Replacements made** (for this element):",
    "сменени {n} места": "{n} places changed",
    "⚠️ няма такъв панел - не е сменено нищо": "⚠️ no such panel - nothing was changed",
    "✖ Махни": "✖ Remove",
    "✅ Замяната е махната.": "✅ The replacement is removed.",
    "↺ Махни замените на този елемент": "↺ Remove the replacements of this element",
    "✅ Замените на елемента са махнати - панелите са {how}.":
        "✅ The replacements of the element are removed - the panels are {how}.",
    "⚙️ Разширено - ширините по сегменти (за редките случаи)": "⚙️ Advanced - the segment widths (for rare cases)",
    "Ширините на всеки сегмент отляво надясно, както в изгледа отпред (напр. „60 | 60 | 30 | 30“). Сборът остава "
    "същият, панелите - само такива, каквито има за реда. Прилага се след замените.":
        "The widths of each segment from left to right, as in the front view (e.g. \"60 | 60 | 30 | 30\"). The total "
        "stays the same, and only panels that exist for the row are allowed. Applied after the replacements.",
    "по алгоритъма стигат": "enough by the algorithm",
    "по алгоритъма не стигат {d}": "short by {d} by the algorithm",
    "⚠️ С дъски не стигат в склада (таб „Складова наличност“):": "⚠️ With timber, not enough in stock (tab “Stock”):",
    "✅ С дъските отпадат липсите на: {items}": "✅ The timber removes the shortage of: {items}",
    "✅ С дъски всички панели и аксесоари стигат": "✅ With timber, all panels and accessories are in stock",
    "Корекциите на бройките и тактовете тук не важат - недостигът „по алгоритъма“ може да се различава от "
    "предупреждението в таб 1.":
        "The quantity corrections and the cycles do not apply here - the shortage \"by the algorithm\" may differ "
        "from the warning in tab 1.",
    "(не е във файловете)": "(not in the files)",
    "„Остават“ - наличността минус нужното за целия проект с дъски (шпилките - заедно с другите TR 12); празна "
    "наличност не се проверява.":
        "\"Remaining\" - the stock minus the need of the whole project with timber (the tie rods - together with the "
        "other TR 12); empty stock is not checked.",
    "🔩 Шпилки зад дъските - изчисление": "🔩 Tie rods behind the timber - calculation",
    "Шпилките минават през панелите, на 5 см от края им (като на схемата на TEKO), по една на ниво: първата на "
    "30 см, после през 30 см нагоре, а където е ригел - 10 см под него. Натискът на прясния бетон (25 kN/m³ x "
    "дълбочината, най-много 60 kN/m²) върху лентата до средата между съседните нива - само проверка: ⚠️ - над "
    "товара на една шпилка TR 12 ({kn} kN). Това е оценка, не данни на TEKO - проверка от конструктор.":
        "The tie rods pass through the panels, 5 cm from their end (as in the TEKO diagram), one per level: the first "
        "at 30 cm, then every 30 cm upwards, and where there is a waling - 10 cm below it. Fresh concrete pressure "
        "(25 kN/m³ x depth, at most 60 kN/m²) on the band up to the middle between the neighbouring levels - only a "
        "check: ⚠️ - above the load of one TR 12 tie rod ({kn} kN). "
        "This is an estimate, not TEKO data - to be checked by a structural engineer.",
    "Край": "End",
    "см": "cm",
    "Ширина на челото (см)": "End width (cm)",
    "Дъски (см)": "Timber (cm)",
    "По нивата: височина - сила - брой": "By levels: height - force - number",
    "На край (бр.)": "Per end (pcs)",
    "Няма елементи с дъски.": "No elements with timber.",
    "📄 Файлове - вариант с дъски": "📄 Files - timber variant",
    "📄 PDF чертежи (с дъски)": "📄 PDF drawings (with timber)",
    "📊 Excel КСС и чертежи (с дъски)": "📊 Excel BoQ and drawings (with timber)",
    "📄 Word оферта (с дъски)": "📄 Word offer (with timber)",
    "📥 Изтегли PDF (с дъски)": "📥 Download PDF (with timber)",
    "📥 Изтегли Excel (с дъски)": "📥 Download Excel (with timber)",
    "📥 Изтегли оферта (с дъски)": "📥 Download offer (with timber)",
    # Наличност от различни документи (29.12.2026)
    '📥 Зареди наличност от файл': '📥 Load stock from a file',
    'Excel (всички листове), CSV, Word, PDF - чете програмата; снимка и сканиран PDF - Gemini. Колоните и артикулите се разпознават сами, неразпознатите се съпоставят на ръка (запомня се за следващия файл). Обновяват се само артикулите от файла - другите остават. Записва се след „✅ Потвърди и запиши“; предишната наличност остава в историята.': 'Excel (all sheets), CSV, Word, PDF - read by the program; photo and scanned PDF - Gemini. Columns and items are recognised automatically, unrecognised ones are matched by hand (remembered for the next file). Only the items in the file are updated - the others stay. Saved after "✅ Confirm and save"; the previous stock stays in the history.',
    'Файл с наличност:': 'Stock file:',
    'Как да се прочете:': 'How to read it:',
    'С AI (Gemini)': 'With AI (Gemini)',
    'Автоматично - таблицата се чете от програмата, снимка и сканиран PDF - с AI. „С AI“ - и за файл с необичайна подредба (изразходва от ограничението на ключа).': 'Automatic - the table is read by the program, photo and scanned PDF - with AI. "With AI" - also for a file with an unusual layout (uses the key\'s quota).',
    '🔍 Прочети файла': '🔍 Read the file',
    '**{file}**: {n} реда - разпознати {ok}, за избор {unknown}, без бройка {no_qty}.': '**{file}**: {n} rows - recognised {ok}, to choose {unknown}, without quantity {no_qty}.',
    'Ще се обновят {updated}, без промяна {unchanged}, нови редове {added}, пропуснати {skipped}; {missing} артикула от склада ги няма във файла - остават, както са.': 'To be updated {updated}, unchanged {unchanged}, new rows {added}, skipped {skipped}; {missing} stock items are not in the file - they stay as they are.',
    '✅ Потвърди и запиши': '✅ Confirm and save',
    '✅ Наличността е обновена от „{file}“: обновени {updated}, нови {added}, без промяна {unchanged}.': '✅ Stock updated from "{file}": updated {updated}, new {added}, unchanged {unchanged}.',
    'Таблица във файла:': 'Table in the file:',
    'реда': 'rows',
    'Таблицата е празна.': 'The table is empty.',
    'Колоните - намерени сами': 'Columns - found automatically',
    '⚠️ Колоните не са намерени - посочете ги': '⚠️ Columns not found - select them',
    'Ред със заглавията (във файла):': 'Header row (in the file):',
    'Наличност': 'Stock',
    'Посочете колоните с наименованието и наличността.': 'Select the columns with the name and the stock.',
    '🤖 Прочетено с AI ({model}) - проверете бройките.': '🤖 Read with AI ({model}) - check the quantities.',
    'AI не намери артикули във файла.': 'AI found no items in the file.',
    'Gemini чете наличността...': 'Gemini is reading the stock...',
    'Файлът се чете с AI, но няма ключ за Gemini (GEMINI_API_KEY).': 'The file is read with AI, but there is no Gemini key (GEMINI_API_KEY).',
    'Ред': 'Row',
    'Във файла': 'In the file',
    'Код': 'Code',
    'Кол. във файла': 'Qty in file',
    '→ Артикул в склада': '→ Stock item',
    '„➕ Нов ред“ - добавя се в склада с името от файла; „— пропусни —“ - не се ползва.': '"➕ Нов ред" (new row) - added to the stock with the name from the file; "— пропусни —" (skip) - not used.',
    'Разпознат': 'Recognised',
    '✅ име': '✅ name',
    '🧠 запомнено': '🧠 remembered',
    '🔤 код': '🔤 code',
    '⚠️ изберете': '⚠️ choose',
    '➕ Събрани от няколко реда във файла: {items}': '➕ Summed from several rows in the file: {items}',
    '{n} реда не са съпоставени - изберете артикул, „➕ Нов ред“ или „— пропусни —“.': '{n} rows are not matched - choose an item, "➕ Нов ред" (new row) or "— пропусни —" (skip).',
}

# Инструкцията за ръчно въвеждане (таб 1)
MANUAL_HELP_BG = (
    "📝 **Инструкция за попълване в таблицата по-долу:**\n"
    "- Изберете **тип елемент**: Колона, Права стена, L-стена, П-стена, T-стена или Шахта.\n"
    "- Всички размери (стени, дебелини, височина) са в **сантиметри**.\n"
    "- За **права стена**: попълнете **Стена A** (дължината) и **Дебелина стена A**.\n"
    "- За **колона**: попълнете **Стена A** и **Дебелина стена A** - колона 50x30: стена A 50 (страна A на чертежа), дебелина 30 (страна B).\n"
    "- За **L-стена**: попълнете **Стена A**, **Стена B** и **Дебелина стена A**.\n"
    "- За **П-стена**: попълнете **Стена A**, **Стена B**, **Стена C** и **Дебелина стена A**.\n"
    "- За **T-стена**: **Стена A** (цялата полка), **Стена B** (реброто, от полката до края му) и **Дебелина стена A**. **Стена C** - мястото на реброто: от левия край на полката до лявото лице на реброто; празно = реброто е в средата на полката. Реброто може да е и до самия край - остава Т-стена. Край 1 е десният край на полката, край 2 - левият, **Затворен край 3** - краят на реброто (само за T-стена).\n"
    "- За **шахта** (затворен правоъгълник от 4 стени): **Стена A** и **Стена B** - външните размери (празна Стена B = квадратна шахта), **Дебелина стена A** - една за четирите стени. Затворени краища няма; вертикализаторите са само отвън.\n"
    "- **Дебелина стена A** е дебелината на целия елемент. **Дебелина стена B / C** (L-, П- и T-стена) се попълва само когато стената е с различна дебелина; празното поле = като стена A (равна на A се изчиства). При T-стена стена A е полката, стена B - реброто, а стена C - полката вляво от реброто (дължината „Стена C“; празна = цялата полка е с дебелина A).\n"
    "- **Затворен край 1 / Затворен край 2** (отметки) за стени, L- и П-стени: челните краища, затворени с панел колкото дебелината. Край 1 е краят на стена A (при права стена - десният), край 2 - краят на последната стена (при права стена - левият). **Всички краища са затворени по подразбиране** - за отворен край махнете отметката.\n"
    "- Непотребните полета за съответния тип могат да се оставят празни — системата автоматично игнорира празни клетки без грешки!"
)
EN[MANUAL_HELP_BG] = (
    "📝 **How to fill in the table below:**\n"
    "- Choose the **element type**: Column, Straight wall, L-wall, U-wall, T-wall or Shaft.\n"
    "- All dimensions (walls, thicknesses, height) are in **centimetres**.\n"
    "- **Straight wall**: fill in **Wall A** (the length) and **Wall A thickness**.\n"
    "- **Column**: fill in **Wall A** and **Wall A thickness** - column 50x30: wall A 50 (side A on the drawing), thickness 30 (side B).\n"
    "- **L-wall**: fill in **Wall A**, **Wall B** and **Wall A thickness**.\n"
    "- **U-wall**: fill in **Wall A**, **Wall B**, **Wall C** and **Wall A thickness**.\n"
    "- **T-wall**: **Wall A** (the whole flange), **Wall B** (the stem, from the flange to its end) and **Wall A thickness**. **Wall C** - the stem position: from the left end of the flange to the left face of the stem; empty = the stem is in the middle of the flange. The stem may be right at the end - it is still a T-wall. End 1 is the right end of the flange, end 2 - the left one, **Closed end 3** - the end of the stem (T-wall only).\n"
    "- **Shaft** (a closed rectangle of 4 walls): **Wall A** and **Wall B** - the outer dimensions (empty Wall B = square shaft), **Wall A thickness** - one for all four walls. There are no closed ends; the push-pull props are outside only.\n"
    "- **Wall A thickness** is the thickness of the whole element. **Wall B / C thickness** (L-, U- and T-wall) is filled in only when that wall has a different thickness; an empty field = same as wall A (equal to A is cleared). For a T-wall, wall A is the flange, wall B is the stem and wall C is the flange left of the stem (the “Wall C” length; empty = the whole flange has the wall A thickness).\n"
    "- **Closed end 1 / Closed end 2** (checkboxes) for walls, L- and U-walls: the ends closed with a panel as wide as the thickness. End 1 is the end of wall A (straight wall - the right one), end 2 - the end of the last wall (straight wall - the left one). **All ends are closed by default** - untick for an open end.\n"
    "- Fields not needed for the type can be left empty — empty cells are ignored without errors!"
)
