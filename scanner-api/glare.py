from __future__ import annotations

from runtime import cv2


def reduce_glare(image):
    if cv2 is None:
        return image
    lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
    l_channel, a_channel, b_channel = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    l_channel = clahe.apply(l_channel)
    corrected = cv2.merge((l_channel, a_channel, b_channel))
    return cv2.cvtColor(corrected, cv2.COLOR_LAB2BGR)


def deskew(image):
    if cv2 is None:
        return image
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 50, 150)
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return image

    largest = max(contours, key=cv2.contourArea)
    if cv2.contourArea(largest) < image.shape[0] * image.shape[1] * 0.30:
        return image

    rect = cv2.minAreaRect(largest)
    angle = rect[-1]
    if abs(angle) < 2:
        return image

    height, width = image.shape[:2]
    matrix = cv2.getRotationMatrix2D((width / 2, height / 2), angle, 1.0)
    return cv2.warpAffine(image, matrix, (width, height), flags=cv2.INTER_CUBIC)
