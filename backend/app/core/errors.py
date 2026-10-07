class AppError(Exception):
    user_message = "Произошла ошибка."

    def __init__(self, message: str | None = None):
        self.user_message = message or self.user_message
        super().__init__(self.user_message)


class TaskNotFound(AppError):
    user_message = "Задача не найдена."


class NotMember(AppError):
    user_message = "Вы не участник этой группы."


class Forbidden(AppError):
    user_message = "Недостаточно прав для этого действия."


class InvalidDeadline(AppError):
    user_message = "Неверная дата. Формат: ДД.ММ.ГГГГ ЧЧ:ММ, например 05.10.2026 18:00"


class DeadlineInPast(AppError):
    user_message = "Дедлайн уже в прошлом."


class UserNotRegistered(AppError):
    user_message = "Пользователь не найден. Он должен написать в группе или запустить бота командой /start."


class TaskAlreadyDone(AppError):
    user_message = "Задача уже выполнена."


class TaskCancelled(AppError):
    user_message = "Задача отменена."


class InvalidInput(AppError):
    user_message = "Некорректные данные."


class InvalidInitData(AppError):
    user_message = "Недействительные данные авторизации Telegram."


class ExpiredInitData(AppError):
    user_message = "Данные авторизации устарели. Откройте приложение заново."


class NotFound(AppError):
    user_message = "Не найдено."
