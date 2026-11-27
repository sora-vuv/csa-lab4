(include "io.lisp")
(defun read-array (base limit)
  (let ((p base) (x 0))
    (loop
      (setq x (read-int))
      (if (= x 0) (return (store32 p 0)))
      (if (= p limit) (return -1))
      (store32 p x)
      (setq p (+ p 4)))))

(defun insertion-sort (base)
  (let ((p base) (q base) (key 0))
    (loop
      (setq key (load32 p))
      (if (= key 0) (return base))
      (setq q p)
      (loop
        (if (= q base) (return q))
        (if (< key (load32 (- q 4)))
            (progn
              (store32 q (load32 (- q 4)))
              (setq q (- q 4)))
            (return q)))
      (store32 q key)
      (setq p (+ p 4)))))

(defun print-array (base)
  (let ((p base))
    (loop
      (if (= (load32 p) 0) (return (write-byte 10)))
      (if (< base p) (write-byte 32))
      (print-int (load32 p))
      (setq p (+ p 4)))))

(let ((base (buffer 1024)))
  (if (= (read-array base (+ base 1020)) 0)
      (print-array (insertion-sort base))
      (puts "Array too long\n")))
