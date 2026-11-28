(include "io.lisp")
; Each cell represents a pair of suffixes. 0 unknown, 1 false, 2 true.
(defun match (pattern text table i j)
  (let ((cell (+ table (+ (* i 32) j))))
    (if (= (load8 cell) 0)
        (store8 cell (+ 1 (step pattern text table i j))))
    (- (load8 cell) 1)))

(defun step (pattern text table i j)
  (let ((p (load8 (+ pattern i))) (c (load8 (+ text j))))
    (if (= p 0)
        (= c 0)
        (if (= p 42)
            (if (match pattern text table (+ i 1) j)
                1
                (if c (match pattern text table i (+ j 1)) 0))
            (if (= c 0)
                0
                (if (if (= p 63) 1 (= p c))
                    (match pattern text table (+ i 1) (+ j 1))
                    0))))))

(let ((pattern (buffer 32)) (text (buffer 32)) (table (buffer 1024)))
  (print-int
    (if (< (read-line pattern 32) 0)
        -858993460
        (if (< (read-line text 32) 0)
            -858993460
            (match pattern text table 0 0))))
  (write-byte 10))
