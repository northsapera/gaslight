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

from threading import Lock


class ThreadSafeCounter:
    def __init__(self, base: int = 0):
        self._counter = base

        self._lock = Lock()

    def inc(self, step: int = 1):
        with self._lock:
            self._counter += step
            return self._counter

    def __call__(self, step: int = 1):
        return self.inc(step)

    def __int__(self) -> int:
        with self._lock:
            return self._counter

    @property
    def value(self):
        return self.__int__()
