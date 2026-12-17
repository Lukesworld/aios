    .section .rodata
    .global photo_jpg_start, photo_jpg_end
    .global clip_mjpeg_start, clip_mjpeg_end
    .align 16
photo_jpg_start:
    .incbin "build/media/sunset.jpg"
photo_jpg_end:
    .align 16
clip_mjpeg_start:
    .incbin "build/media/clip.mjpeg"
clip_mjpeg_end:
