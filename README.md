![Python Version](https://img.shields.io/badge/python-3.13-darkblue?style=flat-square) ![License](https://img.shields.io/badge/license-Apache%202.0-darkgreen?style=flat-square)

# Легковесный геномный сборщик

Сборщик работает по упрощенному алгоритму жадного оверлапа.

Этапы работы сборщика:

1. Инициализация графа: В граф по очереди добавляются риды в качестве нод, находится их перекрытие друг с другом (с предварительной фильтрацией к k-чанкам);
2. Чистка графа: Из графа удаляются транзитивные ребра, тупики и пузыри;
3. Слияние нод: пошаговое слияние нод по самым надежным перекрытиям.

Сборщик построен через генератор, возвращающий свое состояние. Он запускается в отдельном процессе (на втором ядре).

Отрисовкой занимается графический движок. Графика построена на основе QGraphicsScene (декларативная advance-based схема).

Взаимодействие между пользователем, графикой и сборщиком в многопоточной среде настраивается через шину событий.

## Запуск и управление
### Быстрый старт

1. Клонируйте репозиторий:

```bash
git clone https://github.com/northsapera/gaslight.git
cd gaslight
```

2. Инициализируйте виртуальное окружение и установите зависимости:

```bash
# Linux / macOS:
python3 -m venv .venv
source venv/bin/activate
```

```bash
# Windows (PowerShell / CMD):
python -m venv .venv
venv\Scripts\activate
```

```bash
pip install -r requirements.txt
```

3. Консольный запуск:

```bash
python -m run
```

4. Кнопкой ``Browse`` выберите fastq-файл ридов и нажмите ``LOAD``.

### Управление в окне

- Нажатие на кнопку / клавишу "стрелка вправо" - следующий шаг сборки

- Нажатие на комбинацию клавиш "Shift" + "C" - распределить точки по кругу
- Нажатие на комбинацию клавиш "Shift" + "S" - распределить точки по spring layout
- Нажатие на комбинацию клавиш "Shift" + "K" - распределить точки по kamada_kawai layout

- Колесико мыши - масштабирование
- "Стрелка вверх / вниз" - раздуть / собрать ноды

- ЛКМ - перетащить ноду

- ПКМ - перемещение вида

- Навести курсор - подсказка

## Схемы
### Общая архитектурная схема:

```mermaid
flowchart LR
    User([Пользователь])
    Storage[(Дисковое пространство)]
    
    UI{Интерфейс}

    EventBus(((Шина событий)))

    subgraph Orch[Оркестратор]
        Start{{Запуск}}
        Descript{{Расшифровка и проброс ответа сборщика}}
        Manual{{Проброс действий пользователя}}
        Save[/Сохранение результата/]
    end
    
    subgraph IPC[IPC-мост]
        Driver[/Драйвер/]
        Sniffer[/Прослушка/]
    end
    subgraph Eng[Логика сборки в отдельном процессе]
        Dispatcher[Диспетчер]
        Engine[Сборщик]
    end

    subgraph Visual[Визуализатор]
        Transcriptor[Транскриптор команд - верхнеуровневая анимация]
        Container[/Контейнер состояний/]
        Scene["QGraphics сцена"]
    end

    User -->|Нажатие на кнопку| UI
    UI -.->|Публикация события о действии пользователя| EventBus

    EventBus -->|Запрос создания и настройки сборщика| Start
    Storage -.->|Получение ридов| Start
    Start --o|Запуск| Eng
    Start --o|Запуск| IPC

    EventBus -->|Запрос следующего шага сборки| Driver
    Driver -.->|Отправка в межпроцессорную очередь| Dispatcher
    Dispatcher -->|Проброс запроса в логическое ядро| Engine
    Engine -->|Получение ответа| Dispatcher
    Dispatcher -.->|Отправка в межпроцессорную очередь| Sniffer
    Sniffer -.->|Публикация события о шаге сборки| EventBus

    EventBus -->|Запрос дескрипции| Descript
    Descript -.->|Публикация события абстрактной команды| EventBus

    EventBus -->|Запрос на отрисовку по абстрактному описанию| Transcriptor
    Transcriptor -.->|Декларативное описание верхнеуровневой анимации| Container
    Container -->|Получение описания и отрисовка| Scene
    Scene --> UI

    EventBus -->|Запрос действий с командами пользователя над визуализацией| Manual
    Manual -.->|Публиация события| EventBus

    EventBus -->|Запрос сохранения| Save
    Save -->|Сохранение контигов| Storage
```

### Событийная схема:

```mermaid
flowchart LR
    USER([USER])
    UII{UI IN}

    START(START)

    subgraph ENGINE_SIGNAL
        ENGINE_SIGNAL-NEXT(ENGINE_SIGNAL-NEXT)
        ENGINE_SIGNAL-_actualize(ENGINE_SIGNAL-_actualize)
    end

    subgraph VISUAL_SIGNAL
        REFRESH-circle(REFRESH-circle)
        REFRESH-spring(REFRESH-spring)
        REFRESH-kamada_kawai(REFRESH-kamada_kawai)
    end
    
    subgraph EXTRA_COMMAND
        EXTRA_COMMAND-PosZoom(EXTRA_COMMAND-PosZoom)
    end

    ENGINE_RESPONSE(ENGINE_RESPONSE)

    load[(load)]
    Orchestrator.start{{Orchestrator.start}}

    GAsLightDriver.signal[/GAsLightDriver.signal/]
    subgraph CPU[CPU 2]
        assembler.engine[assembler.engine]
    end
    assembler.sniffer[/assembler.sniffer/]

    Orchestrator.descript{Orchestrator.descript}
    Orchestrator.manual_entry{{Orchestrator.manual_entry}}

    subgraph response.action
        new_node((new_node))
        init((init))
        trim((trim))
        merge((merge))
        final((final))
        actualize((actualize))
    end

    subgraph ABSTRACT_COMMAND
        ABSTRACT_COMMAND-InitReadCommand(ABSTRACT_COMMAND-InitReadCommand)
        ABSTRACT_COMMAND-InitGraphCommand(ABSTRACT_COMMAND-InitGraphCommand)
        ABSTRACT_COMMAND-TrimGraphCommand(ABSTRACT_COMMAND-TrimGraphCommand)
        ABSTRACT_COMMAND-MergeNodesCommand(ABSTRACT_COMMAND-MergeNodesCommand)
        ABSTRACT_COMMAND-RefreshGraphCommand(ABSTRACT_COMMAND-RefreshGraphCommand)
        ABSTRACT_COMMAND-Final(ABSTRACT_COMMAND-Final)
    end
    FINAL(FINAL)

    Transcriptor[Transcriptor]
    UIO([UI OUT])

    save[(save)]


    USER --> UII
    UII -.-> START

    UII -.-> ENGINE_SIGNAL-NEXT
    UII -.-> REFRESH-circle
    UII -.-> REFRESH-spring
    UII -.-> REFRESH-kamada_kawai

    UII -.-> EXTRA_COMMAND-PosZoom

    START --> Orchestrator.start
    load -.-> Orchestrator.start
    Orchestrator.start -.-o CPU

    ENGINE_SIGNAL --> GAsLightDriver.signal
    GAsLightDriver.signal -.-> assembler.engine
    assembler.engine -.-> assembler.sniffer

    assembler.sniffer -.-> ENGINE_RESPONSE

    VISUAL_SIGNAL --> Orchestrator.manual_entry

    ENGINE_RESPONSE --> Orchestrator.descript

    Orchestrator.manual_entry -.-> ENGINE_SIGNAL-_actualize

    Orchestrator.descript --> new_node
    Orchestrator.descript --> init
    Orchestrator.descript --> trim
    Orchestrator.descript --> merge
    Orchestrator.descript --> final
    Orchestrator.descript --> actualize

    new_node -.-> ABSTRACT_COMMAND-InitReadCommand
    init -.-> ABSTRACT_COMMAND-InitGraphCommand
    trim -.-> ABSTRACT_COMMAND-TrimGraphCommand
    merge -.-> ABSTRACT_COMMAND-MergeNodesCommand
    actualize -.-> ABSTRACT_COMMAND-RefreshGraphCommand
    final -.-> ABSTRACT_COMMAND-Final
    final -.-> FINAL

    EXTRA_COMMAND --> Transcriptor
    ABSTRACT_COMMAND --> Transcriptor
    Transcriptor --> UIO

    FINAL --> save


    %% Стилизация узлов и групп
    classDef event fill:#d0e8ff,stroke:#1e6bb8,stroke-width:2px,color:#000
    classDef action fill:#ede0ff,stroke:#7a42c4,stroke-width:2px,color:#000
    classDef publisher fill:#ffe4c4,stroke:#d97706,stroke-width:2px,color:#000
    classDef io fill:#d1fae5,stroke:#059669,stroke-width:2px,color:#000

    class START,ENGINE_SIGNAL-NEXT,ENGINE_SIGNAL-_actualize,REFRESH-circle,REFRESH-spring,REFRESH-kamada_kawai,EXTRA_COMMAND-PosZoom,ENGINE_RESPONSE,ABSTRACT_COMMAND-InitReadCommand,ABSTRACT_COMMAND-InitGraphCommand,ABSTRACT_COMMAND-TrimGraphCommand,ABSTRACT_COMMAND-MergeNodesCommand,ABSTRACT_COMMAND-RefreshGraphCommand,ABSTRACT_COMMAND-Final,FINAL,UIO event
    class new_node,init,trim,merge,final,actualize action
    class UII,GAsLightDriver.signal,assembler.sniffer,Orchestrator.descript publisher
    class USER,load,save io
```

## Цитирование

Если вы используете результаты в своих научных работах, пожалуйста, используйте файл [CITATION.cff](./CITATION.cff).