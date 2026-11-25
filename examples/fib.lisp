(include "io.lisp")
(defun fib (n)
  (if (< n 2)
      n
      (+ (fib (- n 1)) (fib (- n 2)))))

(print-int (fib (read-int)))
(write-byte 10)
