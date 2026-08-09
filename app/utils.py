import cv2
import numpy as np


def decode_image(image_bytes: bytes) -> np.ndarray:
    buffer = np.frombuffer(
        image_bytes,
        dtype=np.uint8,
    )
    
    image = cv2.imdecode(
        buffer,
        cv2.IMREAD_COLOR,
    )
    
    if image is None:
        raise ValueError("Unable to decode image")
    
    return image

def rotate_image(
    image: np.ndarray,
    orientation: str,
) -> np.ndarray:
    match orientation:
        case "90":
            return cv2.rotate(
                image,
                cv2.ROTATE_90_COUNTERCLOCKWISE,
            )
        case "270":
            return cv2.rotate(
                image,
                cv2.ROTATE_90_CLOCKWISE,
            )
        case "180":
            return cv2.rotate(
                image,
                cv2.ROTATE_180,
            )
        case _:
            return image

def crop_poly(
    image: np.ndarray,
    poly,
) -> np.ndarray:

    poly = np.asarray(
        poly,
        dtype=np.float32,
    )
    
    tl, tr, br, bl = poly
    
    w = int(max(
        np.linalg.norm(tr - tl),
        np.linalg.norm(br - bl),
    ))
    
    h = int(max(
        np.linalg.norm(bl - tl),
        np.linalg.norm(br - tr),
    ))
    
    dst = np.array([
        [0, 0],
        [w - 1, 0],
        [w - 1, h - 1],
        [0, h - 1],
    ], dtype=np.float32)
    
    matrix = cv2.getPerspectiveTransform(
        poly,
        dst,
    )
    
    return cv2.warpPerspective(
        image,
        matrix,
        (w, h),
    )
