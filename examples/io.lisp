(defun puts (s)
  (let ((p s))
    (loop
      (if (= (load8 p) 0) (return s))
      (write-byte (load8 p))
      (setq p (+ p 1)))))

; Capacity includes the terminating zero. Return -1 on overflow.
(defun read-line (buf capacity)
  (let ((i 0) (c 0))
    (loop
      (setq c (read-byte))
      (if (= c 10)
          (progn
            (store8 (+ buf i) 0)
            (return i)))
      (if (= i (- capacity 1)) (return -1))
      (store8 (+ buf i) c)
      (setq i (+ i 1)))))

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
