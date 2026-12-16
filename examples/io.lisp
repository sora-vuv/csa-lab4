(defun puts (s)
  (let ((p s) (c 0))
    (loop
      (if (setq c (load8 p))
          (write-byte c)
          (return s))
      (setq p (+ p 1)))))

; A CR belongs to the text unless the next byte is LF.
(defun read-line (buf capacity)
  (let ((i 0) (c (read-byte)) (next 0))
    (loop
      (if (= c 13)
          (progn
            (setq next (read-byte))
            (if (= next 10) (setq c 10))))
      (if (= c 10)
          (progn
            (store8 (+ buf i) 0)
            (return i)))
      (if (= i (- capacity 1)) (return -1))
      (store8 (+ buf i) c)
      (setq i (+ i 1))
      (setq c (if (= c 13) next (read-byte))))))

(defun read-int ()
  (let ((c (read-byte)) (sign 1) (n 0))
    (loop
      (if (< 32 c) (return c))
      (setq c (read-byte)))
    (if (= c 45)
        (progn
          (setq sign -1)
          (setq c (read-byte))))
    (loop
      (if (< c 33) (return (* n sign)))
      (setq n (+ (* n 10) (- c 48)))
      (setq c (read-byte)))))

; Use nonpositive numbers so INT_MIN needs no positive counterpart.
(defun digits (n)
  (if (< n -9) (digits (/ n 10)))
  (write-byte (- 48 (% n 10))))

(defun print-int (n)
  (if (< n 0)
      (progn
        (write-byte 45)
        (digits n))
      (digits (- 0 n)))
  n)
