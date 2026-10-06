D0Elet("fib", D0Efix("f", "n",
    D0Eif0(D0Eop2("<=", D0Evar("n"), D0Eint(0)), D0Eint(0),
        D0Eif0(D0Eop2("==", D0Evar("n"), D0Eint(1)), D0Eint(1),
            D0Eop2("+", D0Eapp(D0Evar("f"), D0Eop2("-", D0Evar("n"), D0Eint(1))),
                D0Eapp(D0Evar("f"), D0Eop2("-", D0Evar("n"), D0Eint(2))))))),
    D0Eapp(D0Evar("fib"), D0Eint(8)))
