(include "io.lisp")
(defun fits (a b)
  (= (mulh a b) (if (< (* a b) 0) -1 0)))

; Return status separately. Both error codes are also valid powers.
(defun power (base exp dest)
  (let ((result 1))
    (loop
      (if (= exp 0)
          (progn
            (store32 dest result)
            (return 0)))
      (if (% exp 2)
          (if (fits result base)
              (setq result (* result base))
              (return -858993460)))
      (setq exp (/ exp 2))
      (if exp
          (if (fits base base)
              (setq base (* base base))
              (return -858993460))))))

(defun compute (count answers)
  (if (< count 1)
      -1
      (if (< 1024 count)
          -858993460
          (let ((i 0) (base 0) (exp 0) (status 0))
            (loop
              (if (= i count) (return 0))
              (setq base (read-int))
              (setq exp (read-int))
              (if (< exp 0) (return -1))
              (setq status (power base exp (+ answers (* i 4))))
              (if status (return status))
              (setq i (+ i 1)))))))

(defun print-powers (count answers)
  (let ((i 0))
    (loop
      (if (= i count) (return i))
      (if i (write-byte 32))
      (print-int (load32 (+ answers (* i 4))))
      (setq i (+ i 1)))))

(let ((count (read-int)) (answers (buffer 4096)))
  (let ((status (compute count answers)))
    (if status
        (print-int status)
        (print-powers count answers)))
  (write-byte 10))
