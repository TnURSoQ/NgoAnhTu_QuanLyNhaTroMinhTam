"""New bills use whole meter readings; retain the original precision of issued bills."""
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError

ELECTRIC_MAX = Decimal('99999')
ELECTRIC_STEP = Decimal('1')
ELECTRIC_HELP = 'Chỉ ghi phần nguyên của công tơ, từ 0 đến 99.999 kWh. Ví dụ: công tơ 1.611,9 thì nhập 1.611; không làm tròn lên.'
ELECTRIC_ERROR = 'Chỉ số điện phải là số nguyên từ 0 đến 99.999 kWh. Chỉ ghi phần nguyên của công tơ.'


def electric_reading(value):
    if value is None:
        return None
    try:
        number = Decimal(str(value))
        if not number.is_finite() or not 0 <= number <= ELECTRIC_MAX or number != number.to_integral_value():
            raise ValueError
        return number.quantize(ELECTRIC_STEP)
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError(ELECTRIC_ERROR, code='invalid_electric_reading')


def stored_electric_reading(value):
    """Historical migrations and issued documents keep their original tenths."""
    if value is None:
        return None
    try:
        number = Decimal(str(value))
        if (not number.is_finite() or not 0 <= number <= Decimal('99999.9')
                or number * 10 != (number * 10).to_integral_value()):
            raise ValueError
        return number.quantize(Decimal('0.1'))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError('Chỉ số điện lưu trữ không hợp lệ.', code='invalid_electric_reading')


def whole_electric_baseline(value):
    """A previous closing reading supplies its whole part, never rounded upward."""
    number = stored_electric_reading(value)
    return electric_reading(number.to_integral_value(rounding='ROUND_DOWN')) if number is not None else None


def validate_electric_change(instance, field_name, update_fields=None):
    """Validate new/changed data without rewriting an unchanged historical reading."""
    if update_fields is not None and field_name not in update_fields:
        return
    value = getattr(instance, field_name)
    if value is None:
        return
    if not instance._state.adding:
        old = type(instance).objects.filter(pk=instance.pk).values_list(field_name, flat=True).first()
        if value == old:
            return
    setattr(instance, field_name, electric_reading(value))
