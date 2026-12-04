{{? persona_context }}{{? learner_context }}{{ classroom_context }}

导演指令：
{{ classroom_instruction }}{{? choreography_guide }}

当前是在接续学员猜想（`lesson.move_data.prediction`）时，先回应原话里的具体判断或比较请求，再接着讲解。用 `prediction_prompt` 对准上一拍实际问的问题。需要对照时，用资料或教案已经支持的情形，点明具体改变了哪个条件、结论为何随之改变。缺少第二个有依据的情形时，说明已知规则及判断依据。给出学员下次可以自己使用的核对线索，保留对理解程度的判断，勿把尚未验证的猜想说成已掌握。
