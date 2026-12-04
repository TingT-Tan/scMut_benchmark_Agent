# Smart-seq2 fixed adapter 1.0.0.
# Source: scmut_code/09-fig7.Rmd (counts ~425, PR/F1 ~983, recall ~1353,
# reference F1 ~5060); user supplied these patient-level templates.
# Only parameterization, stable ties, missing handling, seed=1/height=0.
smart_order <- c('Strelka2','cellsnp-lite','Varscan2','GATK','Samtools','Freebayes','Monovar','scAllele')
smart_cols <- tool_cols[smart_order]
smart_check <- function(df) {
  if(any(!as.character(df$Tool) %in% smart_order)) stop('Unknown Smart-seq2 caller/color')
  if(anyDuplicated(df[c('Sample','Tool')])) stop('Duplicate patient/caller plot row')
}
plot_smart_pr <- function(df,reference_name,out) {
 smart_check(df);df$Tool<-factor(df$Tool,levels=smart_order)
 p <- ggplot(df,aes(Sensitivity,Precision,color=Tool)) +
  geom_point(size=4,alpha=.85) + scale_color_manual(values=smart_cols,drop=FALSE) +
  scale_x_continuous(limits=c(0,.8),labels=scales::percent) +
  scale_y_continuous(limits=c(0,.8),labels=scales::percent) + theme_classic(base_size=12) +
  labs(title='Precision vs Sensitivity',subtitle=reference_name,x='Sensitivity (Recall)',y='Precision',color='Tool') +
  theme(axis.text=element_text(size=11),axis.title=element_text(size=13),legend.title=element_text(size=12),legend.text=element_text(size=11))
 save_plot(p,out,6,6);invisible(p)
}
plot_smart_f1 <- function(df,reference_name,out) {
 smart_check(df);vals<-tapply(df$F_measure,df$Tool,median,na.rm=TRUE)
 lev<-names(vals)[order(vals,match(names(vals),smart_order),na.last=TRUE)]
 df$Tool_box<-factor(df$Tool,levels=lev)
 p<-ggplot(df,aes(Tool_box,F_measure,fill=Tool_box)) + geom_boxplot(alpha=.8,outlier.shape=NA) +
  geom_point(position=position_jitter(width=.15,height=0,seed=1),size=1.7,alpha=.6) +
  scale_fill_manual(values=smart_cols) + theme_classic(base_size=12) +
  labs(title='Overall Performance (F-measure)',subtitle=reference_name,x='Tool',y='F-measure') +
  theme(legend.position='none',axis.text.x=element_text(angle=45,hjust=1),axis.text=element_text(size=11),axis.title=element_text(size=13))
 save_plot(p,out,6,6);invisible(p)
}
plot_smart_recall <- function(df,reference_name,out) {
 smart_check(df);vals<-tapply(df$Sensitivity,df$Tool,median,na.rm=TRUE)
 lev<-names(vals)[order(-vals,match(names(vals),smart_order),na.last=TRUE)];df$tool<-factor(df$Tool,levels=lev)
 p<-ggplot(df,aes(tool,Sensitivity,fill=tool)) +
  geom_boxplot(width=.55,outlier.shape=NA,linewidth=.6,alpha=.65) +
  geom_point(aes(color=tool),position=position_jitter(width=.12,height=0,seed=1),size=2.5,alpha=.85) +
  scale_fill_manual(values=smart_cols) + scale_color_manual(values=smart_cols) +
  labs(x=NULL,y='Sensitivity (Recall)',subtitle=reference_name) + theme_classic(base_size=14) +
  theme(legend.position='none',axis.text.x=element_text(angle=45,hjust=1))
 save_plot(p,out,6,6);invisible(p)
}
plot_smart_counts <- function(counts_sum,out) {
 vals<-counts_sum$sd_variant;lev<-as.character(counts_sum$caller)[order(vals,match(counts_sum$caller,smart_order),na.last=TRUE)]
 counts_sum$tool<-factor(counts_sum$caller,levels=lev)
 p<-ggplot(counts_sum,aes(tool,mean_variant,fill=tool)) + geom_col(width=.6,alpha=.8) +
  geom_errorbar(aes(ymin=mean_variant-sd_variant,ymax=mean_variant+sd_variant),width=.2) +
  scale_fill_manual(values=smart_cols) + theme_bw(base_size=12) + labs(x='Variant caller',y='Mean number of variants') +
  theme(legend.position='none',axis.text.x=element_text(angle=45,hjust=1),panel.grid=element_blank())
 save_plot(p,out,6,6);invisible(p)
}
plot_smart_reference_f1 <- function(df,out) {
 p<-ggplot(df,aes(y=Tool,x=Median_delta)) +
  geom_vline(xintercept=0,linetype='dashed',color='grey60',linewidth=.6) +
  geom_segment(aes(x=Q1,xend=Q3,yend=Tool),linewidth=1.4,color='#009E73') +
  geom_point(size=3.8,color='#009E73') +
  labs(title='Performance changes across WES references',subtitle=attr(df,'reference_direction'),x='Change in F1 (percentage points)',y=NULL,
       caption='Points indicate median changes; horizontal lines represent IQR across patients.') +
  theme_classic(base_size=13) + theme(plot.title=element_text(face='bold',size=15),plot.subtitle=element_text(color='grey40',size=12),
  axis.text.y=element_text(size=12),axis.text.x=element_text(size=11),axis.title.x=element_text(size=12),
  plot.caption=element_text(color='grey40',hjust=0,size=10),panel.grid=element_blank())
 save_plot(p,out,7,4.8);invisible(p)
}
