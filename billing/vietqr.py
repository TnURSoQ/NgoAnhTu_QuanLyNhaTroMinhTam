"""Local NAPAS247 QRIBFTTA payload and PNG; no third-party image request.

Fields follow NAPAS VietQR Format v1.0, section 5.2.3 (account transfer),
5.2.5-5.2.8 (currency, amount, country, additional purpose), and CRC16/CCITT.
"""
from binascii import crc_hqx
from io import BytesIO
import re

import qrcode


def _tlv(tag, value):
    if not value.isascii() or len(value) > 99:
        raise ValueError('Invalid VietQR field')
    return f'{tag}{len(value):02d}{value}'


def transfer_payload(bank_bin, account_number, amount, content):
    if (not re.fullmatch(r'[0-9]{6}', bank_bin) or not re.fullmatch(r'[0-9]{1,19}', account_number)
            or type(amount) is not int or not 0 < amount <= 99999999
            or not re.fullmatch(r'[A-Za-z0-9 ]{1,25}', content)):
        raise ValueError('Invalid VietQR transfer')
    receiver = _tlv('00', bank_bin) + _tlv('01', account_number)
    network = _tlv('00', 'A000000727') + _tlv('01', receiver) + _tlv('02', 'QRIBFTTA')
    payload = ('000201010212' + _tlv('38', network) + _tlv('53', '704')
               + _tlv('54', str(amount)) + _tlv('58', 'VN') + _tlv('62', _tlv('08', content)) + '6304')
    return payload + f'{crc_hqx(payload.encode("ascii"), 0xFFFF):04X}'


def qr_png(bank_bin, account_number, amount, content):
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=8, border=4)
    qr.add_data(transfer_payload(bank_bin, account_number, amount, content))
    qr.make(fit=True)
    output = BytesIO()
    qr.make_image(fill_color='black', back_color='white').save(output, format='PNG')
    return output.getvalue()
