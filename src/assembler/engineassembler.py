#    Copyright 2026 Matvey Aleksandrovich Grigoryev

#    Licensed under the Apache License, Version 2.0 (the "License");
#    you may not use this file except in compliance with the License.
#    You may obtain a copy of the License at

#        http://www.apache.org/licenses/LICENSE-2.0

#    Unless required by applicable law or agreed to in writing, software
#    distributed under the License is distributed on an "AS IS" BASIS,
#    WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
#    See the License for the specific language governing permissions and
#    limitations under the License.

"""Сборщик движка. Автоматически создает все зависимости, подписывает на события и выносит процессы."""

import multiprocessing
import threading
import time

from smarteventbus import Event, EventBus, Handler

from src.assembler.engine import *
from src.core.config import Sequence

__all__ = ["create_engine"]


class Engine:
    def __init__(
        self,
        driver: GAsLightDriver,
        assembler_process: multiprocessing.Process,
        sniffer_thread: threading.Thread,
    ):
        self.driver = driver
        self._assembler_process = assembler_process
        self._sniffer_thread = sniffer_thread

        self.running = threading.Event()
        self.running.set()

    def join(self, timeout: float | None = None):
        """Блокирует выполнение до завершения работы движка или по таймауту."""
        try:
            start = time.perf_counter()

            while (
                self._assembler_process.is_alive()
                and self._sniffer_thread.is_alive()
                and self.running.is_set()
            ):
                time.sleep(0.2)
                if timeout is not None and time.perf_counter() - start > timeout:
                    raise TimeoutError("Engine join timeout!")

        except KeyboardInterrupt:
            print("\nПрервано пользователем (Ctrl+C). Очистка ресурсов...")
        finally:
            try:
                self.driver.signal("__END__")
            except Exception:  # noqa: BLE001, S110
                pass

            # Даем потоку и процессу корректно завершиться
            self._sniffer_thread.join(timeout=5.0)

            if self._assembler_process.is_alive():
                self._assembler_process.terminate()
                self._assembler_process.join()

            print("Движок успешно остановлен, ресурсы освобождены.")

    def stop(self):
        """Корректно остановить и завершить работу движка вручную."""
        self.running.clear()
        self.join()


def worker_process(in_queue, out_queue, reads, kwargs):
    dispatcher = GAsLightDispatcher(in_queue, out_queue, reads=reads, **kwargs)
    dispatcher.run()


def sniffer(
    bus: EventBus,
    translator: GAsLightTranslator,
    assembler_process: multiprocessing.Process,
):
    try:
        while True:
            response = translator.run()

            if response == "__END__":
                break

            if response == "STOP":
                break

            bus.publish(
                Event(
                    name="ENGINE_RESPONSE",
                    kwargs={
                        "response": response,
                        "message": f"Получен шаг: {response.step}, действие: {response.action}",
                    },
                )
            )

    finally:
        assembler_process.terminate()
        assembler_process.join()


def create_engine(bus: EventBus, reads: list[Sequence], **kwargs) -> Engine:
    """Создает `ассемблер` со всеми зависимостями и выносит его во второй процесс. Автоматически подписывает `драйвер` на событие `"ENGINE_SIGNAL"`.

    > **Внимание!**\n
    >> Данная функция-фабрика - *единственный* корректный способ создать `ассемблер`. **Строго рекомендуется пользоваться ей.**\
      При несоблюдении этого условия существует риск неправильной инициализации *процессов*, что может приводить к состоянию гонки и крашам.\n
    >> *Отсылание команд `движку` может происходить через событие `Event(name="ENGINE_SIGNAL", meta=FlatDict(signal: EngineInput))` или напрямую через метод `драйвера` `signal` (является потокобезопасным).*\n
    >> *Получение результата работы `движка` происходит через подписку на событие `"ENGINE_RESPONSE"` (поля: `response: AssemblerResponse`, `message: str`).*\n

    Список событий-сигналов для движка:

    - `Event(name="ENGINE_SIGNAL", meta=FlatDict(signal="NEXT"))` -> *Следующий шаг `движка`*.
    
    - `Event(name="ENGINE_SIGNAL", meta=FlatDict(signal="__END__"))` -> *Принудительно завершить работу `движка`*.

    > **Внимание!**\n
    >> **Не забывайте активировать ожидание завершения работы `движка` или вручную его остановить в конце основного кода!**

        ```
            engine = create_engine(...)
            ...
            engine.join() # Ожидание
        ```
    >> ================
        ```
            engine = create_engine(...)
            ...
            engine.stop() # Завершение работы
        ```

    Args:
        bus (EventBus): Ссылка на экземпляр шины.
        reads (list[Sequence]): Список ридов.
        kwargs (**): Настройки движка.

    Returns:
        Engine: Класс `движка`, содержащего метод `join` и `driver` для прямых команд.
    """

    in_queue = multiprocessing.Queue()
    out_queue = multiprocessing.Queue()

    assembler_process = multiprocessing.Process(
        target=worker_process,
        args=(in_queue, out_queue, reads, kwargs),
    )

    assembler_process.start()

    driver = GAsLightDriver(in_queue)
    translator = GAsLightTranslator(out_queue)

    sniffer_thread = threading.Thread(
        target=sniffer,
        kwargs={
            "bus": bus,
            "translator": translator,
            "assembler_process": assembler_process,
        },
        daemon=True,
    )

    bus.subscribe(
        Event(name="ENGINE_SIGNAL"),
        Handler(func=driver.signal),
    )

    sniffer_thread.start()

    return Engine(
        driver=driver,
        assembler_process=assembler_process,
        sniffer_thread=sniffer_thread,
    )
