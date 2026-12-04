"""Install the generated project's dependencies when requested by Copier."""

# Required to run the explicitly requested uv sync.
import shutil
import subprocess  # nosec B404
import sys


def main() -> int:
    """Run uv without a shell and report installation failures in Russian."""
    print("Установка зависимостей: uv sync", file=sys.stderr, flush=True)
    try:
        uv = shutil.which("uv")
        if uv is None:
            raise FileNotFoundError("uv не найден в PATH; установите uv и повторите команду")
        # Fixed argv, resolved uv executable, no shell or template answers in the command.
        result = subprocess.run([uv, "sync"], check=False)  # nosec B603
    except OSError as error:
        print(f"Не удалось запустить uv sync: {error}", file=sys.stderr)
    else:
        if result.returncode == 0:
            return 0
        print(
            f"Не удалось установить зависимости: uv sync завершился с кодом {result.returncode}.",
            file=sys.stderr,
        )
    print(
        "Если каталог проекта остался, исправьте причину ошибки и выполните в нём uv sync. "
        "Иначе повторите создание проекта. Чтобы сохранить новый каталог при ошибке, "
        "добавьте к copier copy флаг --no-cleanup.",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
